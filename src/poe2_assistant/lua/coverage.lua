-- What does this Path of Building version understand and calculate? Read from its data, nothing by hand.
-- Arguments: 1 = mode
--   "lines"            every modifier line (passives, item modifiers, runes, uniques) and every gem stat, with what
--                      PoB makes of it
--   "reads", 2 = build the modifier names the calculation asks for with this build
-- coverage.py puts both together.
local C = dofile(POBTOOL_DIR .. "/common.lua")
local mode, path = POBTOOL_ARGS[1], POBTOOL_ARGS[2]

if mode == "reads" then
	print = function() end
	ConPrintf = function() end
	dofile("HeadlessWrapper.lua")
	local names = {}
	-- Position of the first modifier name in each query's arguments
	local first = { Sum = 3, SumPositiveValues = 3, SumNegativeValues = 3, More = 2, Flag = 2, Override = 2, List = 2,
		Tabulate = 3, Max = 2, Min = 2, HasMod = 3, Combine = 3 }
	for _, class in ipairs({ "ModStore", "ModDB", "ModList" }) do
		local cl = common.classes[class]
		for fn, from in pairs(first) do
			local orig = cl and rawget(cl, fn)
			if orig then
				cl[fn] = function(self, ...)
					for i = from, select("#", ...) do
						local n = select(i, ...)
						if type(n) == "string" then names[n] = true end
					end
					return orig(self, ...)
				end
			end
		end
	end
	loadBuildFromXML(C.readFile(path), "coverage")
	print = C.realPrint
	-- Every skill once as main skill: attack, spell, minion and damage over time take different paths
	local calc = build.calcsTab:GetMiscCalculator()
	for _, g in ipairs(C.skillGroups()) do pcall(calc, { mainSocketGroup = g.index }) end
	local list = {}
	for n in pairs(names) do list[#list + 1] = n end
	C.emit({ names = list })
	return
end

print = function() end
ConPrintf = function() end
dofile("HeadlessWrapper.lua")
newBuild()
print = C.realPrint

local out = {}
local function names(list)
	local res, conds, seen = {}, {}, {}
	for _, m in ipairs(list or {}) do
		-- A modifier can carry another one (for minions, enemies, nearby allies ...): that one is what counts
		local inner = m
		while type(inner.value) == "table" and type(inner.value.mod) == "table" and inner.value.mod.name do inner = inner.value.mod end
		local carrier = inner ~= m and m.name or nil
		local n = (carrier and carrier .. ">" or "") .. tostring(inner.name)
		if not seen[n] then seen[n] = true; res[#res + 1] = n end
		for _, mm in ipairs({ m, inner }) do
			for _, tag in ipairs(mm) do
				if tag.type == "Condition" or tag.type == "ActorCondition" then
					for _, v in ipairs(tag.varList or { tag.var }) do
						if v and not seen["c:" .. v] then seen["c:" .. v] = true; conds[#conds + 1] = v end
					end
				end
			end
		end
	end
	return res, conds
end
local function add(kind, source, line, list, extra)
	local n, c = names(list)
	out[#out + 1] = { k = kind, s = source, l = line, p = list and (extra and "part" or "yes") or "no", n = n, c = c,
		x = extra and extra ~= line and extra or nil }
end
local function parse(kind, source, line)
	line = line:gsub("{[^}]*}", "")
	if line:match("%S") then
		-- Ranges are read at their top value, as PoB does for a shown item
		local ok, l = pcall(itemLib.applyRange, line, 1)
		local list, extra = modLib.parseMod(ok and l or line)
		add(kind, source, line, list, extra)
	end
end

-- Passive tree (current version), with PoB's own handling of modifiers over several lines
for _, node in pairs(build.spec.tree.nodes) do
	if node.sd and node.dn and node.type ~= "Mastery" and node.type ~= "ClassStart" then
		local kind = node.ascendancyName and "ascendancy" or node.type == "Keystone" and "keystone" or node.type == "Notable" and "notable" or "passive"
		for i, line in ipairs(node.sd) do
			local m = node.mods and node.mods[i]
			if m and not m.combined then
				add(kind, node.dn .. (node.ascendancyName and " (" .. node.ascendancyName .. ")" or ""), line, m.list, m.extra)
			end
		end
	end
end
-- Item modifiers
for group, mods in pairs(data.itemMods) do
	if group ~= "Runes" then
		for id, mod in pairs(mods) do
			for _, line in ipairs(mod) do parse("mod " .. group, id, line) end
		end
	end
end
for name, slots in pairs(data.itemMods.Runes) do
	for slot, mod in pairs(slots) do
		for _, line in ipairs(mod) do parse("rune", name .. " (" .. slot .. ")", line) end
	end
end
-- Uniques: read as items, so PoB sorts out variants, headers and implicits
for _, list in pairs(data.uniques) do
	for _, raw in pairs(list) do
		if type(raw) == "string" then
			local ok, item = pcall(function() return new("Item"):Item("Rarity: Unique\n" .. raw) end)
			if ok and item and item.base then
				for _, ln in ipairs({ "enchantModLines", "implicitModLines", "explicitModLines" }) do
					for _, ml in ipairs(item[ln] or {}) do parse("unique", item.title or item.name, ml.line) end
				end
			end
		end
	end
end
-- Gems: each stat of each gem, by what PoB maps it to
local gems = {}
for id, gem in pairs(data.gems) do
	local ge = gem.grantedEffect
	if ge and not ge.hidden then
		local g = { name = gem.name, support = ge.support and true or false, tier = gem.Tier, type = gem.gemType, stats = {} }
		local seen = {}
		local effects = { ge }
		for _, e in ipairs(gem.additionalGrantedEffects or {}) do effects[#effects + 1] = e end
		for _, e in ipairs(effects) do
			for _, set in ipairs(e.statSets or {}) do
				local values = {}
				for _, cs in ipairs(set.constantStats or {}) do if cs[2] ~= 0 then values[cs[1]] = cs[2] end end
				for _, st in ipairs(set.stats or {}) do values[st] = values[st] or 1 end
				for stat, value in pairs(values) do
					if not seen[stat] then
						seen[stat] = true
						local map = set.statMap and set.statMap[stat]
						local ok, lines = pcall(data.describeStats, { [stat] = value }, set.statDescriptionScope or "gem_stat_descriptions")
						local text = ok and type(lines) == "table" and lines[1] or nil
						local n, c = {}, {}
						if map then n, c = names(map) end
						-- Without a description the stat is internal; it only matters if PoB maps it
						if text or (map and #n > 0) then
							g.stats[#g.stats + 1] = { id = stat, l = text, p = map and (#n > 0 and "yes" or "empty") or "no", n = n, c = c }
						end
					end
				end
			end
		end
		gems[#gems + 1] = g
	end
end
local version = io.open("../.version", "r")
C.emit({ lines = out, gems = gems, tree = build.spec.treeVersion, pob = version and version:read("*l") or nil })
