-- Example: boot, press Start a few times, then report a byte and take screenshots.
-- python3 -m snes_hack_kit.mesen game.sfc examples/boot_screenshot.lua -p FRAMES=600 --shots shots/
H.run(function()
  H.wait(tonumber(H.param("FRAMES", "300")))
  H.shot("boot")
  for _ = 1, 3 do H.press("start", 6, 80) end
  H.shot("after_start")
  H.report("BYTE", "$0000=%02X", H.read(0x0000))
  H.dump("oam", 0, 544, H.mem.oam)
end)
