-- Soul Link • read-only DeSmuME observer (Lua 5.1). See EMULATOR.md.
-- The local launcher passes a separate directory and immutable identity per player.
local function log(message)
    -- Older Windows builds display Lua console output with the ANSI codepage.
    -- Keep files in UTF-8 but limit the console to portable characters.
    print(("[Soul Link] " .. message):gsub("ä","ae"):gsub("ü","ue"):gsub("ö","oe")
        :gsub("Ä","Ae"):gsub("Ü","Ue"):gsub("Ö","Oe"):gsub("ß","ss")
        :gsub("·","-"):gsub("[^ -~]","?") .. "")
end
local cfg = SOULLINK_CONFIG
if not cfg then
    local source = debug.getinfo(1, "S").source
    cfg = dofile((source:match("^@(.+[/\\])") or "") .. "config.lua")
end
assert(type(cfg) == "table" and cfg.run_id and cfg.player_id and cfg.places and cfg.out_dir,
       "Bitte die erzeugte SoulLink.lua mit der Spielerzuordnung starten.")
local dir = cfg.out_dir:gsub("[/\\]+$", "") .. "/"
local function currentBinding()
    if not cfg.binding_file then return true end
    local file = io.open(cfg.binding_file, "rb")
    if not file then return false end
    local key = file:read("*l")
    file:close()
    return key == cfg.binding
end
local function read(path)
    local f = io.open(dir .. path, "rb")
    if not f then return end
    local value = f:read("*l")
    f:close()
    return value
end

-- Publish immutable events by renaming a fully closed file on the same volume.
-- Only this profile's replaceable status files can be removed by the observer.
local function publish(path, value, replace)
    local target = dir .. path
    local tmp = target .. ".tmp"
    local f = assert(io.open(tmp, "wb"))
    local ok, err = f:write(value, "\n")
    local closed, closeErr = f:close()
    assert(ok, err)
    assert(closed, closeErr)
    if replace then os.remove(target) end
    assert(os.rename(tmp, target))
end

local function quote(text)
    return '"' .. text:gsub('[%c"\\]', function(c)
        return string.format("\\u%04x", c:byte())
    end) .. '"'
end

local function json(data)
    local parts = {}
    for k,v in pairs(data) do
        parts[#parts+1] = quote(k) .. ":" .. (type(v) == "number" and string.format("%.0f", v) or quote(v))
    end
    table.sort(parts)
    return "{" .. table.concat(parts, ",") .. "}"
end

local previousSecond, anchor, tick, precise = os.time(), nil, 0, false
local function timestamp()
    local now = os.time() * 1000
    local value = tonumber(read("clock.txt") or "")
    local fresh = value and value % 1 == 0 and value >= now - 250 and value < now + 1100
    precise = fresh or false
    -- Windows CRT os.clock measures elapsed time. Only interpolate after a
    -- second boundary, and never drift into a different wall clock second.
    local elapsed = anchor and math.floor((os.clock() - anchor) * 1000) or 0
    local ms = fresh and value or now + math.min(999, math.max(0, elapsed))
    tick = math.max(ms, tick + 1)
    return tick
end

local lastState, lastBeat
local function heartbeat(state, message, place)
    local key = state .. message .. (place or "")
    if key == lastState and lastBeat == os.time() then return end
    local packet = {state=state, message=message, place_id=place, at_ms=timestamp()}
    if not precise and state ~= "error" then
        packet.message = message .. " · Lokale Uhr, Verbindung prüfen"
    end
    publish("heartbeat.json", json(packet), true)
    if key ~= lastState then log(message) end
    lastState, lastBeat = key, os.time()
end

local emitted = {}
local function emit(kind, id, fields)
    if emitted[id] then return end
    local marker, filename = id .. ".state", id .. ".json"
    if not read(marker) then
        assert(currentBinding(), "Spielerprofil gewechselt. SoulLink.lua neu starten.")
        fields.kind, fields.event_id = kind, id
        fields.player_id, fields.run_id = cfg.player_id, cfg.run_id
        fields.at_ms = fields.at_ms or timestamp()
        if not read(filename) then publish(filename, json(fields)) end
        publish(marker, tostring(fields.at_ms))
        log(id .. " " .. (fields.status or tostring(fields.species_id or "")))
    end
    emitted[id] = true
end

local readByte = assert(memory.readbyte)
local readWord = assert(memory.readwordunsigned or memory.readword)
local readDword = assert(memory.readdwordunsigned or memory.readdword)
local function u16(p) return readWord(p) % 65536 end
local function u32(p) return readDword(p) % 4294967296 end
local function pointer(p, bytes)
    return p >= 0x02000000 and p % 4 == 0 and p + bytes <= 0x02400000
end

-- Generation IV PK4: 128-byte box payload seeded with its checksum, then
-- party data with a separate PID seed. Keep products exact in a Lua double.
local xor = assert(bit and bit.bxor, "DeSmuME mit Lua-bit wird benötigt.")
local function step(seed)
    return (seed * 0x4E6D + (seed % 65536) * 0x41C60000 + 0x6073) % 4294967296
end
local function decrypt(address, seed)
    seed = step(seed)
    return xor(u16(address), math.floor(seed / 65536)), seed
end

local growth = {0,0,0,0,0,0, 1,1,2,3,2,3, 1,1,2,3,2,3, 1,1,2,3,2,3}
local attacks = {1,1,2,3,2,3, 0,0,0,0,0,0, 2,3,1,1,3,2, 2,3,1,1,3,2}
local function mon(p)
    local pid, flags, checksum = u32(p), u16(p+4), u16(p+6)
    if flags ~= 0 then return end -- skip temporary decryption and corrupt records
    local order = math.floor(pid / 8192) % 32 % 24 + 1
    local speciesWord, ivHighWord = growth[order] * 16, attacks[order] * 16 + 9
    local seed, sum, word, species = checksum, 0
    for i=0,63 do
        word, seed = decrypt(p + 8 + 2*i, seed)
        sum = sum + word
        if i == speciesWord then species = word end
        if i == ivHighWord and math.floor(word / 16384) % 2 == 1 then return end -- egg
    end
    if sum % 65536 ~= checksum or species < 1 or species > 493 then return end
    local level, hp, maximum
    level, seed = decrypt(p + 0x8C, step(step(pid)))
    hp, seed = decrypt(p + 0x8E, seed)
    maximum = decrypt(p + 0x90, seed)
    level = level % 256
    if level < 1 or level > 100 or maximum < 1 or maximum > 999 or hp > maximum then return end
    return {pid=string.format("%08X",pid), species=species, level=level, hp=hp}
end

local function partyCount(p)
    if not pointer(p, 8 + 6*236) then return end
    local max, count = u32(p), u32(p+4)
    if max > 0 and max <= 6 and count <= max then return count end
end

-- The enemy is not at a fixed offset. Follow only the live field task and
-- BattleSetup belonging to this save, this map and this battle overlay.
local function resolve(field, save, map, child)
    local task = u32(field + 0x10)
    local overlay = child ~= 0 and u32(child+0xC) == 12
    local args = overlay and u32(child+0x18)
    local match
    local function consider(p)
        if not pointer(p, 0x1D4) or u32(p+0x1C0) ~= save or u32(p+0x158) ~= map then return true end
        if u32(p+0x14) > 6 or (overlay and p ~= args) then return true end
        for slot=1,4 do
            local count = partyCount(u32(p+slot*4))
            if not count or (slot <= 2 and count < 1) then return true end
        end
        if match and match ~= p then return false end
        match = p
        return true
    end
    for depth=1,16 do
        if task == 0 then break end
        if not pointer(task, 0x1C) or u32(task+0x18) ~= field then return end
        local env = u32(task+0xC)
        if not consider(env) or (pointer(env,20) and not consider(u32(env+0x10))) then return end
        task = u32(task)
    end
    if task ~= 0 or not match then return end
    local enemy = u32(match+8)
    return {
        addr=match, player=u32(match+4), enemy=enemy, pid=string.format("%08X",u32(enemy+8)),
        kind=u32(match), outcome=u32(match+0x14), active=overlay,
        system=overlay and u32(child+0x1C) or 0,
    }
end

local function method(setup, base)
    local rod, terrain = u32(setup+0x1D0), u32(setup+0x150)
    if rod == 1 and terrain == 7 then return "fish" end -- includes fishing while surfing
    if rod ~= 0 then return end
    local surfing = readByte(base+0xE294) == 2
    if terrain == 7 and surfing then return "surf" end
    if not surfing and terrain < 12 and terrain ~= 7 then return "land" end
end

-- Read the live player party in battle, even in trainer encounters. Its
-- members must be present in the player's save. Do not follow enemy slots.
local eeveeEvolution = {
    [134]=true, [135]=true, [136]=true, [196]=true, [197]=true, [470]=true, [471]=true,
}
local function observeParty(party, own, saved)
    local count = partyCount(party)
    if not count then return end
    for i=0,count-1 do
        local p = party+8+236*i
        local pid = u32(p)
        if own[pid] then
            local pokemon = mon(p)
            -- Record actual party membership, including a first observation
            -- after reloading. The host checks whether this PID was an Eevee.
            if saved and pokemon and eeveeEvolution[pokemon.species] then
                emit("evolution", "evolution-" .. pokemon.pid, {
                    pokemon_id=pokemon.pid, species_id=pokemon.species, level=pokemon.level
                })
            end
            if pokemon and pokemon.hp == 0 then
                emit("faint", "faint-" .. pokemon.pid, {
                    pokemon_id=pokemon.pid, species_id=pokemon.species, level=pokemon.level
                })
            end
        end
    end
end

local pending, active, emptyLab, lastIssue
local savedBattle = read("battle.state")
local outcomes = {"ko", "failed", "failed", "caught", "run", "run"}
local function battle(b, base, map, place)
    if not b then
        pending = nil
        if active and not active.done then
            lastIssue = "Kampfende fehlt. Bitte Verlauf prüfen."
        end
        active = nil
        return
    end
    if b.kind % 2 == 1 then return "battle", "Trainerkampf · Teamüberwachung" end
    if b.kind == 1024 then return "battle", "Fangvorführung · kein Versuch" end
    if b.kind ~= 0 and b.kind ~= 256 and b.kind ~= 32 and b.kind ~= 4096 then
        return "warning", "Unbekannter Kampftyp " .. b.kind .. " · Verlauf prüfen"
    end
    if not place then return "warning", "Unbekannter Fangort · Karte " .. map end
    if partyCount(b.enemy) ~= 1 then return "warning", "Mehrfachkampf · Verlauf prüfen" end
    local key = tostring(b.addr) .. "-" .. b.pid
    if not pending or pending.key ~= key then
        local previousKey, previousTime = (savedBattle or ""):match("^(%S+) (%d+)$")
        pending = {key=key, resumed=previousKey==key, at=previousKey==key and tonumber(previousTime) or timestamp()}
    end
    if not active or active.key ~= key then
        -- Timestamp the first encounter task, but never charge an attempt
        -- until overlay 12 confirms the battle really started.
        local at = pending.at
        local id = "b-" .. b.pid .. "-" .. string.format("%.0f", at)
        if not b.active then
            -- A restart in the finishing parent task may still recover the
            -- result of a previously confirmed encounter, never open a new one.
            if not pending.resumed or b.outcome == 0 or not read("start-" .. id .. ".state") then return end
        end
        local enemy = mon(b.enemy+8)
        if not enemy then return "warning", "Gegnerdaten ungültig · warte" end
        local how = method(b.addr, base)
        if not how then return "warning", "Fangmethode unklar · Verlauf prüfen" end
        local binding = key .. " " .. string.format("%.0f",at)
        if binding ~= savedBattle then
            publish("battle.state", binding, true)
            savedBattle = binding
        end
        emit("start", "start-" .. id, {
            battle_id=id, pokemon_id=b.pid, species_id=enemy.species, level=enemy.level,
            at_ms=at, method=how, place_id=place,
        })
        active = {key=key, id=id, at=at, how=how}
        lastIssue = nil
    end
    if b.outcome ~= 0 and not active.done then
        emit("result", "result-" .. active.id, {
            battle_id=active.id, pokemon_id=b.pid, status=outcomes[b.outcome],
            at_ms=math.max(active.at+1, timestamp()),
        })
        active.done = true
    end
    local label = ({fish="Angeln", surf="Surfen", land="Land"})[active.how]
    return "battle", label .. (active.done and " · Ergebnis erfasst" or " · Wilder Kampf")
end

local function sample()
    if previousSecond ~= os.time() or not lastBeat then
        if not currentBinding() then
            return heartbeat("error", "Spielerprofil gewechselt. SoulLink.lua neu starten.")
        end
        if previousSecond ~= os.time() then previousSecond, anchor = os.time(), os.clock() end
    end
    local code = string.char(readByte(0x02FFFE0C), readByte(0x02FFFE0D),
                             readByte(0x02FFFE0E), readByte(0x02FFFE0F))
    local rev = readByte(0x02FFFE1E)
    if code == "\0\0\0\0" then return heartbeat("waiting", "Warte auf ROM") end
    local game = ({IPGD="SoulSilver", IPKD="HeartGold", IPGE="SoulSilver", IPKE="HeartGold"})[code]
    if not game or rev ~= 0 then
        return heartbeat("error", "ROM nicht unterstützt · " .. code:gsub("[^A-Z0-9]","?") .. " Rev. " .. rev)
    end
    if game ~= cfg.game then
        return heartbeat("error", "Falsche Edition · erwartet " .. cfg.game .. ", geladen " .. game)
    end
    if code ~= "IPGD" and cfg.allow_unverified ~= true then
        return heartbeat("error", "Für " .. code .. " ist keine Erkennung freigegeben. Geprüftes Profil IPGD Rev. 0.")
    end

    local base = u32(code:sub(4) == "D" and 0x0211184C or 0x0211186C)
    local function waiting() return heartbeat("waiting", code .. " · Warte auf Spielwelt") end
    if not pointer(base, 0xE298) then return waiting() end
    local field = u32(base+0x1C)
    if not pointer(field, 0x24) then return waiting() end
    local process, save, location = u32(field), u32(field+0xC), u32(field+0x20)
    if not pointer(process,8) or not pointer(save,4) or not pointer(location,20) then return waiting() end
    if save ~= base+0xCFE0 or location ~= base+0xE224 then
        return heartbeat("error", "Speicherprofil passt nicht · " .. code)
    end
    local party, map, child = base+0xD080, u32(location), u32(process+4)
    if child ~= 0 and not pointer(child,0x20) then return waiting() end
    local count = partyCount(party)
    if not count or u32(party) ~= 6 or map > 1000 then return waiting() end
    local place = cfg.places[map]
    if map == 61 then place = "newbark" end
    -- Only the actual 0 → 1 transition in Elm's lab qualifies. Never read
    -- the three choices or promote an existing party on script startup.
    if map ~= 61 then emptyLab = nil
    elseif count == 0 then emptyLab = save
    elseif count == 1 and emptyLab == save then
        local starter = mon(party+8)
        if starter then
            local id = "s-" .. starter.pid
            emit("starter", "starter-" .. id, {
                pokemon_id=starter.pid, species_id=starter.species, level=starter.level,
                battle_id=id, place_id=place, method="starter",
            })
            emptyLab = nil
        end
    end

    local own = {}
    for i=0,count-1 do own[u32(party+8+236*i)] = true end
    local b = resolve(field, save, map, child)
    local state, message = battle(b, base, map, place)
    if b and pointer(b.system,0x78) and u32(b.system+0x2C) == b.kind then
        observeParty(u32(b.system+0x68), own)
    end
    if b then observeParty(b.player, own) end
    observeParty(party, own, true)
    if not b and child ~= 0 and u32(child+0xC) == 12 then
        return heartbeat("warning", "Kampfdaten noch nicht lesbar", place)
    end
    if not b and savedBattle then
        os.remove(dir .. "battle.state")
        savedBattle = nil
    end
    if state then return heartbeat(state, message, place) end
    if lastIssue then return heartbeat("warning", lastIssue, place) end
    local label = code == "IPGD" and "Aktiv" or "Ungeprüftes Profil"
    heartbeat("ready", label .. " · " .. code .. " · Team " .. count .. "/6 · Karte " .. map, place)
end

local previousError
assert(emu.registerafter, "DeSmuME mit emu.registerafter erforderlich")
emu.registerafter(function()
    local ok, failure = pcall(sample)
    if not ok then
        if previousError ~= failure then log(tostring(failure)) end
        previousError = failure
        pcall(heartbeat, "error", "Lesen oder Export fehlgeschlagen · Lua-Konsole prüfen")
    else
        previousError = nil
    end
end)
if emu.registerexit then
    emu.registerexit(function() pcall(heartbeat, "waiting", "Lua gestoppt") end)
end
log("Aktiv - Lua-Konsole offen lassen.")
