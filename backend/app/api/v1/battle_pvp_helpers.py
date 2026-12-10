"""Pure PvP room Lua scripts, validation helpers, and response serializers."""

from __future__ import annotations

import secrets
from typing import Any, Literal, cast

from fastapi import HTTPException, status

from app.schemas.battle import (
    BattleCardDTO,
    PvpChallengeDTO,
    PvpRoomResponse,
    PvpRoundResultDTO,
    PvpSeatDTO,
    SynergyBonusDTO,
)

PVP_ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _pvp_redis_key(room_code: str) -> str:
    return f"codemon:pvp:{room_code.upper()}"


def _pvp_events_channel(room_code: str) -> str:
    return f"codemon:pvp:events:{room_code.upper()}"


_PVP_PLAY_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then return {'ERR', '404', 'PvP room not found'} end
local state = cjson.decode(raw)
if state['status'] ~= 'ACTIVE' or state['round_phase'] ~= 'PICK' then
    return {'ERR', '400', 'Room is not in card selection phase'}
end
local seat = ARGV[1]
local seat_obj = state[seat]
if not seat_obj or seat_obj == cjson.null then
    return {'ERR', '400', 'Seat is not occupied'}
end
if tostring(seat_obj['token'] or '') ~= ARGV[2] then
    return {'ERR', '403', 'Invalid or missing seat authentication token'}
end
local found = false
for _, card in ipairs(seat_obj['deck']) do
    if card['slug'] == ARGV[3] then
        found = true
        break
    end
end
if not found then
    return {'ERR', '400', "Selected card is not in seat's deck"}
end
seat_obj['picked_slug'] = ARGV[3]
local encoded = cjson.encode(state)
redis.call('SET', KEYS[1], encoded, 'EX', tonumber(ARGV[4]))
return {'OK', encoded}
"""

_PVP_SET_CHALLENGE_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then return raw end
local state = cjson.decode(raw)
if state['status'] ~= 'ACTIVE' or state['round_phase'] ~= 'PICK' then
    return raw
end
local hs = state['host']['picked_slug']
local gs = state['guest'] and state['guest'] ~= cjson.null and state['guest']['picked_slug'] or nil
if not hs or hs == cjson.null or not gs or gs == cjson.null then
    return raw
end
state['round_phase'] = 'CHALLENGE'
state['host']['answer'] = cjson.null
state['guest']['answer'] = cjson.null
state['active_challenge'] = cjson.decode(ARGV[1])
local used = state['used_challenge_ids'] or {}
table.insert(used, ARGV[2])
state['used_challenge_ids'] = used
local encoded = cjson.encode(state)
redis.call('SET', KEYS[1], encoded, 'EX', tonumber(ARGV[3]))
return encoded
"""

_PVP_RECORD_ANSWER_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then return {'ERR', '404', 'PvP room not found'} end
local state = cjson.decode(raw)
if state['status'] ~= 'ACTIVE' or state['round_phase'] ~= 'CHALLENGE' then
    return {'ERR', '400', 'Room is not in active challenge phase'}
end
local chal = state['active_challenge']
if not chal or chal == cjson.null or chal['challenge_id'] ~= ARGV[3] then
    return {'ERR', '400', 'No matching active challenge'}
end
local seat = ARGV[1]
local seat_obj = state[seat]
if not seat_obj or seat_obj == cjson.null then
    return {'ERR', '400', 'Seat is not occupied'}
end
if tostring(seat_obj['token'] or '') ~= ARGV[2] then
    return {'ERR', '403', 'Invalid or missing seat authentication token'}
end
if seat_obj['answer'] ~= nil and seat_obj['answer'] ~= cjson.null then
    return {'ERR', '400', 'Seat already submitted an answer for this round'}
end
seat_obj['answer'] = cjson.decode(ARGV[4])
local ha = state['host']['answer']
local ga = state['guest'] and state['guest'] ~= cjson.null and state['guest']['answer'] or nil
local action = 'WAIT'
if ha ~= nil and ha ~= cjson.null and ga ~= nil and ga ~= cjson.null then
    state['round_phase'] = 'RESOLVING'
    action = 'RESOLVE'
end
local encoded = cjson.encode(state)
redis.call('SET', KEYS[1], encoded, 'EX', tonumber(ARGV[5]))
return {action, encoded}
"""


def _decode_redis_item(item: Any) -> str:
    if isinstance(item, bytes):
        return item.decode("utf-8")
    return str(item)


def _raise_lua_error(code_str: str, detail: str) -> None:
    code_int = int(code_str)
    raise HTTPException(status_code=code_int, detail=detail)


def _generate_room_code() -> str:
    return "".join(secrets.choice(PVP_ROOM_ALPHABET) for _ in range(6))


def _verify_seat_token(seat_obj: dict[str, Any], provided_token: str) -> None:
    expected = str(seat_obj.get("token") or "")
    if not expected or not secrets.compare_digest(provided_token, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing seat authentication token",
        )


def _to_pvp_room_response(
    raw: dict[str, Any],
    *,
    seat_token: str | None = None,
    remediation_workspace_url: str | None = None,
) -> PvpRoomResponse:
    host_raw = raw["host"]
    guest_raw = raw.get("guest")
    chal_raw = raw.get("active_challenge")
    res_raw = raw.get("last_round_result")
    raw_phase = raw.get("round_phase", "PICK")
    exposed_phase = "CHALLENGE" if raw_phase == "RESOLVING" else raw_phase
    synergies_raw = raw.get("active_synergies") or host_raw.get("active_synergies") or []

    return PvpRoomResponse(
        room_code=raw["room_code"],
        status=cast(Literal["WAITING", "ACTIVE", "WIN", "LOSS"], raw["status"]),
        ranked=bool(raw.get("ranked", False)),
        round_number=int(raw["round_number"]),
        round_phase=cast(Literal["PICK", "CHALLENGE", "DONE"], exposed_phase),
        seat_token=seat_token,
        host=PvpSeatDTO(
            name=host_raw["name"],
            elo=int(host_raw["elo"]),
            hp=int(host_raw["hp"]),
            max_hp=int(host_raw["max_hp"]),
            picked_slug=host_raw.get("picked_slug"),
            has_answered=host_raw.get("answer") is not None,
            deck=[BattleCardDTO(**c) for c in host_raw["deck"]],
        ),
        guest=(
            PvpSeatDTO(
                name=guest_raw["name"],
                elo=int(guest_raw["elo"]),
                hp=int(guest_raw["hp"]),
                max_hp=int(guest_raw["max_hp"]),
                picked_slug=guest_raw.get("picked_slug"),
                has_answered=guest_raw.get("answer") is not None,
                deck=[BattleCardDTO(**c) for c in guest_raw["deck"]],
            )
            if guest_raw is not None
            else None
        ),
        active_challenge=(
            PvpChallengeDTO(
                challenge_id=chal_raw["challenge_id"],
                concept_slug=chal_raw["concept_slug"],
                title=chal_raw["title"],
                prompt=chal_raw["prompt"],
                language=chal_raw["language"],
                buggy_code=chal_raw["buggy_code"],
                sample_input=chal_raw["sample_input"],
                expected_output=chal_raw["expected_output"],
                time_limit_seconds=int(chal_raw["time_limit_seconds"]),
            )
            if chal_raw is not None
            else None
        ),
        active_synergies=[SynergyBonusDTO(**s) for s in synergies_raw],
        last_round_result=(
            PvpRoundResultDTO(**res_raw) if res_raw is not None else None
        ),
        remediation_workspace_url=remediation_workspace_url,
        elo_before=raw.get("elo_before"),
        elo_after=raw.get("elo_after"),
        elo_delta=raw.get("elo_delta"),
    )
