-- Synthetic Shadow builds for the build analysis: one per engine and one full of contradictions.
-- Argument 1 = output folder. Run with: python tests/make_shadow_builds.py <folder>
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.newBuild()
local outDir = POBTOOL_ARGS[1]

local GEAR = {
	["Body Armour"] = "Swiftstalker Coat", Helmet = "Desert Cap", Gloves = "Utility Wraps", Boots = "Cavalry Boots",
	Belt = "Heavy Belt", ["Ring 1"] = "Ruby Ring", ["Ring 2"] = "Pearl Ring", Amulet = "Pearlescent Amulet",
}
local PHYS = { "120% increased Physical Damage", "Adds 12 to 24 Physical Damage", "15% increased Attack Speed" }

local BUILDS = {
	{ name = "blades", ascendancy = "Infiltrator", weapons = { "Cinquedea", "Cinquedea" },
		skills = { "Whirling Blades", "Blade Vortex|Excision", "Blade of Night", "Shroud" },
		nodes = { "Shuriken ", "Lasting Anguish", "Target: Maligaro's Workshop" } },
	{ name = "poison", ascendancy = "Assassin", weapons = { "Honed Dagger", "Honed Dagger" }, skills = { "Viper Strike", "Shroud" },
		nodes = { "Lethal Venom" } },
	{ name = "darkness", ascendancy = "Assassin", weapons = { "Spectral Kris", "Spectral Kris" },
		skills = { "Shadow Assault|Dark Torture", "Blade of Night", "Whirling Blades", "Shroud|Conceal", "Grim Bargain" },
		nodes = { "Dark Fortune", "From the Shadows", "A Debt to Darkness", "Deceptive Coin" } },
	{ name = "traps", ascendancy = "Infiltrator", weapons = { "Honed Dagger" }, skills = { "Cluster Trap", "Null Trap", "Detonate", "Shroud" },
		nodes = { "Expert Planning", "Engineering Enigma", "Devastating Devices" } },
	-- Everything the knowledge base warns about
	{ name = "contradictions", ascendancy = "Assassin", weapons = { "Midnight Dirk", "Midnight Dirk" },
		weaponLines = { "Adds 40 to 80 Fire Damage", "60% increased Spell Damage" }, unique = "Sorrowshroud",
		skills = { "Viper Strike|Impale", "Whirling Blades|Excision", "Ethereal Knives", "Cluster Trap|Chain Reaction", "Jagged Edge" },
		nodes = { "Lethal Venom", "Stacking Toxins", "Lasting Toxins", "Crimson Assault" } },
}

local function unique(name)
	for _, list in pairs(data.uniques) do
		for _, raw in pairs(list) do
			if type(raw) == "string" and raw:match("^%s*([^\n]+)") == name then return "Rarity: Unique\n" .. raw end
		end
	end
	error("Unknown unique: " .. name)
end

local report = {}
for _, b in ipairs(BUILDS) do
	newBuild()
	build.characterLevelAutoMode = false  -- otherwise PoB derives the level from the few points spent
	build.characterLevel = 90
	for id, class in pairs(build.spec.tree.classes) do
		if class.name == "Shadow" then
			build.spec:SelectClass(id)
			for i, a in pairs(class.classes or class.ascendancies or {}) do
				if (a.name or a.id) == b.ascendancy then build.spec:SelectAscendClass(i) end
			end
		end
	end
	assert(build.spec.curAscendClassName == b.ascendancy, b.ascendancy)
	local function wear(slotName, raw)
		local item = new("Item"):Item(raw)
		assert(item.base, "Unknown base: " .. raw)
		item:BuildModList()
		build.itemsTab:AddItem(item, true)
		build.itemsTab.slots[slotName]:SetSelItemId(item.id)
	end
	for i, w in ipairs(b.weapons) do
		local implicits = {}
		for l in (data.itemBasesByName[w][1].implicit or ""):gmatch("[^\n]+") do implicits[#implicits + 1] = itemLib.applyRange(l, 1) end
		wear("Weapon " .. i, "Rarity: Rare\nTest\n" .. w .. "\nQuality: 20\nImplicits: " .. #implicits .. "\n"
			.. table.concat(implicits, "\n") .. (#implicits > 0 and "\n" or "") .. table.concat(b.weaponLines or PHYS, "\n"))
	end
	for slotName, g in pairs(GEAR) do
		wear(slotName, "Rarity: Rare\nTest\n" .. g .. "\n+80 to maximum Life\n+30% to Fire Resistance\n+30% to Cold Resistance\n+30% to Lightning Resistance\n+25 to all Attributes\n+100 to Accuracy Rating")
	end
	if b.unique then wear("Body Armour", unique(b.unique)) end
	for _, s in ipairs(b.skills) do
		local lines = {}
		for gem in s:gmatch("[^|]+") do lines[#lines + 1] = gem .. " " .. (#lines == 0 and 20 or 1) .. "/0  1" end
		build.skillsTab:PasteSocketGroup(table.concat(lines, "\n"))
	end
	for _, wanted in ipairs(b.nodes) do
		local best
		for _, node in pairs(build.spec.nodes) do
			if node.dn == wanted and node.type ~= "Normal" and node.path and (not best or #node.path < #best.path) then best = node end
		end
		assert(best, "No path to " .. wanted)
		build.spec:AllocNode(best)
	end
	build.mainSocketGroup = 1
	build.buildFlag = true
	runCallback("OnFrame")
	local f = assert(io.open(outDir .. "/shadow-" .. b.name .. ".xml", "wb"))
	f:write(build:SaveDB(b.name))
	f:close()
	local unknown = {}
	for _, g in ipairs(build.skillsTab.socketGroupList) do
		for _, gem in ipairs(g.gemList) do if not gem.gemData then unknown[#unknown + 1] = gem.nameSpec end end
	end
	report[#report + 1] = { name = b.name, points = (build.spec:CountAllocNodes()), dps = build.calcsTab.mainOutput.CombinedDPS, unknownGems = unknown }
end
C.emit(report)
