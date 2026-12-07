-- snes-hack-kit harness: prepended to every script run by snes_hack_kit.mesen.
-- Lets a test be written top to bottom as a coroutine:
--
--   H.run(function()
--     H.press("start", 4)                          -- hold Start for 4 frames, then release
--     H.wait_until(function() return H.read(0xD1) == 2 end, 3000, "game mode")
--     H.wait(60)
--     H.shot("after_start")                        -- screenshot, collected by the Python side
--     H.report("MODE", "%02X", H.read(0xD2))       -- one result line: "MODE 00"
--   end)
--
-- Everything is print-only: no file access is needed (Mesen's "Allow access to I/O and OS functions" can stay off).
-- Output protocol, one line each: "TAG text", "PNG tag hex", "DUMP tag hex", and "HARNESS done|timeout|error ...".

H = {}
H.frame = 0
H.params = HARNESS_PARAMS or {}
H.mem = {
  wram = emu.memType.snesWorkRam,
  vram = emu.memType.snesVideoRam,
  oam = emu.memType.snesSpriteRam,
  cgram = emu.memType.snesCgRam,
  cpu = emu.memType.snesMemory,     -- the CPU's view, 24-bit addresses
}

local input, held, co, wake_at, max_frames = {}, {}, nil, 0, (HARNESS_MAX_FRAMES or 36000)

-- Parameters passed with -p NAME=VALUE (strings; use tonumber for numbers).
function H.param(name, default)
  local v = H.params[name]
  if v == nil then return default end
  return v
end

-- Memory. mem defaults to work RAM ($7E:0000-$7F:FFFF as 0-$1FFFF).
function H.read(addr, mem) return emu.read(addr, mem or H.mem.wram) end
function H.read16(addr, mem) return H.read(addr, mem) | (H.read(addr + 1, mem) << 8) end
function H.write(addr, value, mem) emu.write(addr, value, mem or H.mem.wram) end
function H.state() return emu.getState() end      -- CPU/PPU registers, e.g. H.state()["cpu.pc"]

-- Results.
function H.report(tag, fmt, ...) print(tag .. " " .. string.format(fmt or "", ...)) end
local function hex(s)
  local t = {}
  for i = 1, #s do t[i] = string.format("%02x", s:byte(i)) end
  return table.concat(t)
end
function H.shot(tag) print("PNG " .. tag .. " " .. hex(emu.takeScreenshot())) end
function H.dump(tag, start, length, mem)
  local t = {}
  for i = 0, length - 1 do t[#t + 1] = string.format("%02x", H.read(start + i, mem)) end
  print("DUMP " .. tag .. " " .. table.concat(t))
end

-- Input on controller port 1. buttons: "start", "b+y", "right+b", ... (a b x y l r start select up down left right)
local function parse(buttons)
  local t = {}
  for b in string.gmatch(buttons or "", "[^+%s]+") do t[b] = true end
  return t
end
function H.hold(buttons) held = parse(buttons) end
function H.release() held = {} end
function H.press(buttons, frames, gap)
  H.hold(buttons); H.wait(frames or 2)
  H.release(); H.wait(gap or 2)
end

-- Waiting (only inside H.run).
function H.wait(frames)
  wake_at = H.frame + (frames or 1)
  coroutine.yield()
end
function H.wait_until(cond, timeout, what)
  local limit = H.frame + (timeout or 3600)
  while not cond() do
    if H.frame >= limit then error("timed out waiting for " .. (what or "a condition"), 0) end
    H.wait(1)
  end
end

-- Mesen's exec callback: fn(address) runs when the CPU executes an instruction in [first, last] (24-bit).
function H.on_exec(first, last, fn)
  emu.addMemoryCallback(fn, emu.callbackType.exec, first, last or first, emu.cpuType.snes, H.mem.cpu)
end

function H.finish(code)
  print("HARNESS done")
  emu.stop(code or 0)
end

function H.run(fn)
  co = coroutine.create(function() fn(); H.finish(0) end)
end

emu.addEventCallback(function()
  local t = {}
  for k, v in pairs(held) do t[k] = v end
  emu.setInput(t, 0)
end, emu.eventType.inputPolled)

emu.addEventCallback(function()
  H.frame = H.frame + 1
  if co and coroutine.status(co) ~= "dead" and H.frame >= wake_at then
    local ok, err = coroutine.resume(co)
    if not ok then
      print("HARNESS error " .. tostring(err))
      emu.stop(2)
    end
  end
  if H.frame >= max_frames then
    print("HARNESS timeout frame " .. H.frame)
    emu.stop(3)
  end
end, emu.eventType.endFrame)
