-- Trial item swap: how do stats and damage change when an item is equipped?
-- Arguments: 1 = path to the build XML, 2 = file with the item text, 3 = slot or "auto"
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local raw = C.readFile(POBTOOL_ARGS[2]):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")
local wanted = POBTOOL_ARGS[3] or "auto"

local item = new("Item"):Item(raw)
if not item.base then
	C.emit({ error = "PoB could not read the item (unknown base type). Copy the full item text from the game (Ctrl+C while hovering the item)." })
	return
end
if item.type == "Jewel" then
	-- Jewels go into passive tree sockets; the caller runs jewels.lua instead
	C.emit({ isJewel = true })
	return
end
-- The item's real quality counts (PoB's NormaliseQuality would raise anything below 20 % to 20 %, which
-- overstates a trade item). Without a quality line the item has none.
if item.base.quality and not item.quality then item.quality = 0 end
item:BuildModList()
-- The same item at the highest quality it can be raised to (shown as an extra, never as the main number)
local maxed
if item.base.quality and (item.quality or 0) < item.base.quality and not item.corrupted and not item.mirrored
	and item.base.type ~= "Charm" then
	maxed = new("Item"):Item(raw)
	maxed.quality = item.base.quality
	maxed:BuildModList()
end

-- Lines PoB does not understand are not part of the calculation
local unsupported = {}
for _, listName in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
	for _, ml in ipairs(item[listName] or {}) do
		if ml.extra then unsupported[#unsupported + 1] = ml.line end
	end
end

local function candidateSlots()
	if wanted ~= "auto" then
		if not build.itemsTab.slots[wanted] then return nil end
		return { wanted }
	end
	if item.type == "Ring" then return { "Ring 1", "Ring 2" } end
	if item.base.weapon and not item.base.tags.twohand then return { "Weapon 1", "Weapon 2" } end
	if item.type == "Shield" or item.type == "Quiver" or item.type == "Focus" then return { "Weapon 2" } end
	return { item:GetPrimarySlot() }
end

local slots = candidateSlots()
if not slots then
	C.emit({ error = "Unknown slot: " .. tostring(wanted) })
	return
end

local calc = build.calcsTab:GetMiscCalculator()
-- Stats with the main damage skill, so skill-dependent values such as leech are filled in
local mainIdx = C.mainDamageGroup(calc)
local base = calc({ mainSocketGroup = mainIdx })
local result = {
	item = C.itemSummary(item),
	mainSkill = C.mainSkillName(),
	requirements = item.requirements and {
		level = item.requirements.level, str = item.requirements.str,
		dex = item.requirements.dex, int = item.requirements.int,
	} or nil,
	unsupportedLines = unsupported,
	before = { stats = C.stats(base), dps = C.dpsBySkill(calc) },
	options = {},
}
for _, slotName in ipairs(slots) do
	local extra = { repSlotName = slotName, repItem = item }
	local ok, o = pcall(calc, { repSlotName = slotName, repItem = item, mainSocketGroup = mainIdx })
	if ok then
		result.options[#result.options + 1] = {
			slot = slotName,
			replaces = C.itemSummary(C.equipped(slotName)) or "(empty)",
			stats = C.stats(o),
			dps = C.dpsBySkill(calc, extra),
			attributeSwap = C.attributeSwap(calc, { repSlotName = slotName, repItem = item, mainSocketGroup = mainIdx }, o),
		}
		-- Skills granted by the replaced item that the new one does not grant, and the other way round
		local lost, gained, had = {}, {}, {}
		for n in pairs(C.lostGrantedSkills(slotName, item)) do lost[#lost + 1] = n end
		for n in pairs(C.grantedSkillNames(C.equipped(slotName))) do had[n] = true end
		for n in pairs(C.grantedSkillNames(item)) do if not had[n] then gained[#gained + 1] = n end end
		table.sort(lost); table.sort(gained)
		result.options[#result.options].lostSkills = lost
		result.options[#result.options].newSkills = gained
		if maxed then
			local ok2, o2 = pcall(calc, { repSlotName = slotName, repItem = maxed, mainSocketGroup = mainIdx })
			if ok2 then
				result.options[#result.options].atMaxQuality = { quality = maxed.quality, dps = C.dps(o2),
					stats = { TotalEHP = o2.TotalEHP, Life = o2.Life } }
			end
		end
	else
		result.options[#result.options + 1] = { slot = slotName, error = tostring(o) }
	end
end
C.emit(result)
