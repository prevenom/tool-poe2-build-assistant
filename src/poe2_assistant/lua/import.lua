-- Imports character data (JSON from the PoE API) into a build with PoB's own import, without a window.
-- Same choices as PoB's import tab: jewels, skills and items are cleared first, the weapon swap is imported.
-- Arguments: 1 = path to the build XML (a new build if the file does not exist yet), 2 = file with the
--            character JSON, 3 = output file
-- (run without the quest overlay, so the build's own Configuration is saved unchanged)
local C = dofile(POBTOOL_DIR .. "/common.lua")
local existing = io.open(POBTOOL_ARGS[1], "rb")
if existing then
	existing:close()
	C.loadBuild(POBTOOL_ARGS[1])
else
	C.newBuild()
end
local dkjson = require("dkjson")

local data, _, err = dkjson.decode(C.readFile(POBTOOL_ARGS[2]))
if not (data and data.character) then
	C.emit({ error = "The character data could not be read: " .. tostring(err) })
	return
end
local char = data.character

local it = build.importTab
it.controls.charImportTreeClearJewels.state = true
it.controls.charImportItemsClearSkills.state = true
it.controls.charImportItemsClearItems.state = true
it.controls.charImportItemsIgnoreWeaponSwap.state = false

-- The API calls both places of Prospero's Coins "AssassinCoins" and numbers them with x. PoB's import knows
-- "AssassinCoin1" and "AssassinCoin2" and leaves out everything else without a word
for _, list in ipairs({ char.equipment or {}, char.jewels or {} }) do
	for _, item in ipairs(list) do
		if item.inventoryId == "AssassinCoins" then item.inventoryId = "AssassinCoin" .. ((item.x or 0) + 1) end
	end
end
-- Items PoB still leaves out (unknown place or base) are reported instead of missing silently
local skipped, importItem = {}, it.ImportItem
it.ImportItem = function(self, itemData, slotName, ...)
	local before = #build.itemsTab.itemOrderList
	local res = importItem(self, itemData, slotName, ...)
	if #build.itemsTab.itemOrderList == before and itemData.inventoryId ~= "Chakra" then
		local name = itemData.name and #itemData.name > 0 and itemData.name .. ", " or ""
		skipped[#skipped + 1] = { name = name .. tostring(itemData.typeLine or itemData.baseType), place = itemData.inventoryId }
	end
	return res
end
it:ImportPassiveTreeAndJewels(char)
it:ImportItemsAndSkills(char)
build.buildFlag = true
runCallback("OnFrame")

local out = io.open(POBTOOL_ARGS[3], "wb")
out:write(build:SaveDB("import"))
out:close()
C.emit({ ok = true, name = char.name, level = char.level, class = char.class, skipped = skipped })
