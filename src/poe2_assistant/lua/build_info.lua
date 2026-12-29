-- Build overview: class, level, stats, damage per skill, equipment, skills.
-- Arguments: 1 = path to the build XML
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local calc = build.calcsTab:GetMiscCalculator()
-- Stats with the main damage skill, so skill-dependent values such as leech are filled in
local mainIdx = C.mainDamageGroup(calc)
local base = calc({ mainSocketGroup = mainIdx })

local equipment = {}
for _, slot in ipairs(build.itemsTab.orderedSlots) do
	local item = C.equipped(slot.slotName)
	if item and not slot.nodeId then  -- skip jewels socketed in the passive tree
		equipment[#equipment + 1] = { slot = slot.slotName, item = C.itemSummary(item) }
	end
end

-- Main equipment slots without an item (Weapon 2 is left out: it is empty with a two-handed weapon)
local emptySlots = {}
for _, slotName in ipairs({ "Weapon 1", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt" }) do
	if not C.equipped(slotName) then emptySlots[#emptySlots + 1] = slotName end
end

-- Can the amulet still allocate a notable? Free jewel sockets: allocated ones and those up to 4 points away
local amulet, noAnoint = C.equipped("Amulet"), nil
if amulet then
	noAnoint = not amulet.corrupted
	for _, ml in ipairs(amulet.enchantModLines or {}) do
		if ml.line:find("^Allocates ") then noAnoint = false end
	end
end
local freeSockets = {}
for id, node in pairs(build.spec.nodes) do
	local slotName = "Jewel " .. id
	if node.type == "Socket" and not node.ascendancyName and build.itemsTab.slots[slotName] and not C.equipped(slotName)
		and (node.alloc or node.path and node.pathDist and node.pathDist <= 4) then
		freeSockets[#freeSockets + 1] = node.alloc and 0 or node.pathDist
	end
end
table.sort(freeSockets)

C.emit({
	class = build.spec.curClassName,
	ascendancy = build.spec.curAscendClassName,
	level = build.characterLevel,
	mainSkill = C.mainSkillName(),
	stats = C.stats(base),
	dps = C.dpsBySkill(calc),
	equipment = equipment,
	emptySlots = emptySlots,
	amuletWithoutAnoint = noAnoint or nil,
	freeJewelSockets = freeSockets,  -- points needed for each
	skills = C.skillGroups(),
	config = C.configSettings(),
	mechanicsNotCalculated = C.uncalculatedMechanics(mainIdx, C.dps(base)),
	points = (build.spec:CountAllocNodes()),  -- passive points as PoB counts them
})
