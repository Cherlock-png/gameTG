"""
Blackjack Duel — FastAPI + WebSocket сервер
Railway запускає автоматично через Procfile
"""

import asyncio, random, string, json, os
from typing import Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def root():
    return {"status": "Blackjack Duel server running ✅"}

@app.get("/health")
def health():
    return {"ok": True}

# ─── КОЛОДА ─────────────────────────────────────────────────────────────────

SUITS = ['♠','♥','♦','♣']
RANKS = ['A','2','3','4','5','6','7','8','9','10','J','Q','K']

def new_deck():
    d = [{"r": r, "s": s} for s in SUITS for r in RANKS]
    random.shuffle(d)
    return d

def card_val(c):
    if c["r"] == "A":    return 11
    if c["r"] in "JQK":  return 10
    return int(c["r"])

def hand_total(hand):
    v, aces = 0, 0
    for c in hand:
        v += card_val(c)
        if c["r"] == "A": aces += 1
    while v > 21 and aces:
        v -= 10; aces -= 1
    return v

# ─── КІМНАТИ ─────────────────────────────────────────────────────────────────

rooms: dict[str, dict] = {}   # room_id → room state
conns: dict[str, list[WebSocket]] = {}  # room_id → [ws, ws]

def make_room_id():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

PHASES = ["waiting", "betting", "player1_turn", "player2_turn", "dealer_turn", "result"]

def new_room(creator_id: str, creator_name: str) -> dict:
    return {
        "id": None,
        "phase": "waiting",
        "deck": new_deck(),
        "players": {
            "1": {"tg_id": creator_id, "name": creator_name, "balance": 1000, "bet": 0, "hand": [], "done": False},
            "2": None,
        },
        "dealer_hand": [],
        "dealer_hidden": True,
        "bets_confirmed": 0,
        "round": 0,
    }

def get_player_slot(room, tg_id):
    for slot, p in room["players"].items():
        if p and p["tg_id"] == tg_id:
            return slot
    return None

async def broadcast(room_id: str, msg: dict):
    dead = []
    for ws in conns.get(room_id, []):
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        conns[room_id].remove(ws)

def room_snapshot(room: dict, viewer_slot: str) -> dict:
    """Серіалізує стан кімнати для конкретного гравця"""
    p1 = room["players"]["1"]
    p2 = room["players"]["2"]
    dealer_hand = room["dealer_hand"]
    if room["dealer_hidden"] and dealer_hand:
        dealer_vis = [dealer_hand[0], {"r":"?","s":"?"}] + dealer_hand[2:]
    else:
        dealer_vis = dealer_hand
    return {
        "type": "state",
        "room_id": room["id"],
        "phase": room["phase"],
        "round": room["round"],
        "viewer_slot": viewer_slot,
        "dealer": {"hand": dealer_vis, "total": hand_total([c for c in dealer_hand if c["r"]!="?"])},
        "players": {
            "1": {**p1, "total": hand_total(p1["hand"])} if p1 else None,
            "2": {**p2, "total": hand_total(p2["hand"])} if p2 else None,
        },
    }

# ─── REST endpoints (для бота) ────────────────────────────────────────────────

class CreateRoomReq(BaseModel):
    tg_id: str
    name: str

class JoinRoomReq(BaseModel):
    room_id: str
    tg_id: str
    name: str

@app.post("/rooms/create")
def create_room(req: CreateRoomReq):
    room_id = make_room_id()
    room = new_room(req.tg_id, req.name)
    room["id"] = room_id
    rooms[room_id] = room
    conns[room_id] = []
    return {"room_id": room_id}

@app.post("/rooms/join")
def join_room(req: JoinRoomReq):
    room = rooms.get(req.room_id)
    if not room:
        return {"error": "Кімнату не знайдено"}
    if room["players"]["2"]:
        return {"error": "Кімната вже заповнена"}
    if room["players"]["1"]["tg_id"] == req.tg_id:
        return {"error": "Не можна грати з собою"}
    room["players"]["2"] = {"tg_id": req.tg_id, "name": req.name, "balance": 1000, "bet": 0, "hand": [], "done": False}
    room["phase"] = "betting"
    return {"ok": True, "opponent": room["players"]["1"]["name"]}

@app.get("/rooms/{room_id}")
def get_room_info(room_id: str):
    room = rooms.get(room_id)
    if not room: return {"error": "not found"}
    return {
        "phase": room["phase"],
        "p1_name": room["players"]["1"]["name"] if room["players"]["1"] else None,
        "p2_name": room["players"]["2"]["name"] if room["players"]["2"] else None,
    }

# ─── WEBSOCKET ────────────────────────────────────────────────────────────────

@app.websocket("/ws/{room_id}/{tg_id}")
async def ws_endpoint(ws: WebSocket, room_id: str, tg_id: str):
    await ws.accept()
    room = rooms.get(room_id)
    if not room:
        await ws.send_json({"type":"error","msg":"Кімнату не знайдено"})
        await ws.close(); return

    slot = get_player_slot(room, tg_id)
    if not slot:
        await ws.send_json({"type":"error","msg":"Ви не учасник цієї кімнати"})
        await ws.close(); return

    conns[room_id].append(ws)
    await ws.send_json(room_snapshot(room, slot))

    # якщо обидва підключились і фаза betting → повідомити
    if room["phase"] == "betting":
        await broadcast(room_id, {"type":"notify","msg":"⚔️ Обидва гравці у кімнаті! Робіть ставки."})

    try:
        while True:
            data = await ws.receive_json()
            action = data.get("action")

            # ─ СТАВКА ─
            if action == "bet" and room["phase"] == "betting":
                amount = int(data.get("amount", 0))
                p = room["players"][slot]
                if amount <= 0 or amount > p["balance"]:
                    await ws.send_json({"type":"error","msg":"Невірна ставка"})
                    continue
                if p["bet"] > 0:
                    await ws.send_json({"type":"error","msg":"Ставку вже зроблено"})
                    continue
                p["bet"] = amount
                p["balance"] -= amount
                room["bets_confirmed"] += 1
                await broadcast(room_id, {"type":"notify","msg":f"✅ {p['name']} зробив ставку ${amount}"})

                if room["bets_confirmed"] == 2:
                    await start_round(room, room_id)

            # ─ ХІТ ─
            elif action == "hit":
                p = room["players"][slot]
                if not _is_player_turn(room, slot):
                    continue
                p["hand"].append(room["deck"].pop())
                await broadcast(room_id, room_snapshot(room, slot))
                await broadcast(room_id, room_snapshot(room, _other(slot)))
                if hand_total(p["hand"]) >= 21:
                    await finish_player_turn(room, room_id, slot)

            # ─ СТЕНД ─
            elif action == "stand":
                if not _is_player_turn(room, slot):
                    continue
                await finish_player_turn(room, room_id, slot)

            # ─ ПОДВОЇТИ ─
            elif action == "double":
                p = room["players"][slot]
                if not _is_player_turn(room, slot):
                    continue
                if p["balance"] < p["bet"]:
                    await ws.send_json({"type":"error","msg":"Недостатньо коштів"})
                    continue
                p["balance"] -= p["bet"]
                p["bet"] *= 2
                p["hand"].append(room["deck"].pop())
                await broadcast(room_id, room_snapshot(room, slot))
                await broadcast(room_id, room_snapshot(room, _other(slot)))
                await finish_player_turn(room, room_id, slot)

            # ─ НОВА ГРА ─
            elif action == "new_round":
                if room["phase"] == "result":
                    await reset_round(room, room_id)

    except WebSocketDisconnect:
        if ws in conns.get(room_id, []):
            conns[room_id].remove(ws)

def _other(slot):
    return "2" if slot == "1" else "1"

def _is_player_turn(room, slot):
    return room["phase"] == f"player{slot}_turn"

async def start_round(room: dict, room_id: str):
    room["deck"] = new_deck()
    room["dealer_hand"] = []
    room["dealer_hidden"] = True
    for p in room["players"].values():
        if p: p["hand"] = []; p["done"] = False

    # роздаємо по 2 карти кожному + дилеру
    for _ in range(2):
        for p in room["players"].values():
            if p: p["hand"].append(room["deck"].pop())
        room["dealer_hand"].append(room["deck"].pop())

    room["phase"] = "player1_turn"
    room["round"] += 1
    await broadcast(room_id, {"type":"notify","msg":"🃏 Карти роздано! Ходить гравець 1."})
    await broadcast(room_id, room_snapshot(room, "1"))
    await broadcast(room_id, room_snapshot(room, "2"))

    # авто-блекджек
    p1 = room["players"]["1"]
    if hand_total(p1["hand"]) == 21:
        await finish_player_turn(room, room_id, "1")

async def finish_player_turn(room: dict, room_id: str, slot: str):
    room["players"][slot]["done"] = True
    other = _other(slot)

    if room["phase"] == f"player{slot}_turn":
        next_phase = f"player{other}_turn"
        room["phase"] = next_phase
        p_other = room["players"][other]
        msg = f"↩️ Хід {p_other['name']}!"
        await broadcast(room_id, {"type":"notify","msg":msg})
        await broadcast(room_id, room_snapshot(room, "1"))
        await broadcast(room_id, room_snapshot(room, "2"))

        if hand_total(p_other["hand"]) == 21:
            await finish_player_turn(room, room_id, other)
    else:
        await dealer_play(room, room_id)

async def dealer_play(room: dict, room_id: str):
    room["phase"] = "dealer_turn"
    room["dealer_hidden"] = False
    await broadcast(room_id, {"type":"notify","msg":"🤖 Хід дилера..."})
    await broadcast(room_id, room_snapshot(room, "1"))
    await broadcast(room_id, room_snapshot(room, "2"))
    await asyncio.sleep(0.8)

    while hand_total(room["dealer_hand"]) < 17:
        room["dealer_hand"].append(room["deck"].pop())
        await broadcast(room_id, room_snapshot(room, "1"))
        await broadcast(room_id, room_snapshot(room, "2"))
        await asyncio.sleep(0.7)

    await resolve(room, room_id)

async def resolve(room: dict, room_id: str):
    room["phase"] = "result"
    dv = hand_total(room["dealer_hand"])
    p1 = room["players"]["1"]
    p2 = room["players"]["2"]
    pv1 = hand_total(p1["hand"])
    pv2 = hand_total(p2["hand"])

    def score(pv, bet):
        """Скільки гравець отримує від дилера"""
        if pv > 21: return 0          # bust → програш
        if dv > 21: return bet * 2    # дилер bust → виграш
        if pv > dv:  return bet * 2
        if pv == dv: return bet       # нічия
        return 0

    win1 = score(pv1, p1["bet"])
    win2 = score(pv2, p2["bet"])

    # дуель: якщо обидва побили дилера — порівнюємо між собою
    both_beat_dealer = (pv1 <= 21 and (dv > 21 or pv1 > dv)) and \
                       (pv2 <= 21 and (dv > 21 or pv2 > dv))

    duel_winner = None
    if both_beat_dealer:
        if pv1 > pv2:   duel_winner = "1"
        elif pv2 > pv1: duel_winner = "2"
        # при рівних — нічия, обидва повертають ставки

    total_pot = p1["bet"] + p2["bet"]

    if duel_winner == "1":
        p1["balance"] += p1["bet"] + p2["bet"]   # забирає весь банк
        p2["balance"] += 0
        summary = f"⚔️ {p1['name']} виграв дуель і забирає банк ${total_pot}!"
    elif duel_winner == "2":
        p2["balance"] += p1["bet"] + p2["bet"]
        p1["balance"] += 0
        summary = f"⚔️ {p2['name']} виграв дуель і забирає банк ${total_pot}!"
    else:
        # стандартне порівняння з дилером
        p1["balance"] += win1
        p2["balance"] += win2
        parts = []
        if win1 > p1["bet"]:  parts.append(f"✅ {p1['name']} +${win1 - p1['bet']}")
        elif win1 == p1["bet"]: parts.append(f"🤝 {p1['name']} нічия")
        else: parts.append(f"❌ {p1['name']} -${p1['bet']}")
        if win2 > p2["bet"]:  parts.append(f"✅ {p2['name']} +${win2 - p2['bet']}")
        elif win2 == p2["bet"]: parts.append(f"🤝 {p2['name']} нічия")
        else: parts.append(f"❌ {p2['name']} -${p2['bet']}")
        summary = " | ".join(parts)

    p1["bet"] = 0; p2["bet"] = 0
    room["bets_confirmed"] = 0

    await broadcast(room_id, {"type":"notify","msg":summary})
    await broadcast(room_id, room_snapshot(room, "1"))
    await broadcast(room_id, room_snapshot(room, "2"))

    # якщо хтось банкрут — завершити гру
    losers = [p for p in [p1, p2] if p["balance"] <= 0]
    if losers:
        for lp in losers:
            winner = p1 if lp == p2 else p2
            await broadcast(room_id, {
                "type":"game_over",
                "msg":f"🏆 {winner['name']} виграв гру! {lp['name']} банкрут.",
                "winner_slot": "1" if winner == p1 else "2"
            })

async def reset_round(room: dict, room_id: str):
    room["bets_confirmed"] = 0
    room["phase"] = "betting"
    for p in room["players"].values():
        if p: p["bet"] = 0; p["hand"] = []; p["done"] = False
    room["dealer_hand"] = []
    await broadcast(room_id, {"type":"notify","msg":"🔄 Новий раунд! Робіть ставки."})
    await broadcast(room_id, room_snapshot(room, "1"))
    await broadcast(room_id, room_snapshot(room, "2"))
