-- The game text behind the knowledge base, read from PoB's data: passives, gems, uniques, bases and coins of a class,
-- and the game constants. For every modifier line also whether PoB understands it.
-- Arguments: 1 = class name (e.g. "Shadow"), 2 = gem level for the numbers (default 20)
-- knowledge.py looks things up in it, works out what feeds what, and notices when a text has changed.
local C = dofile(POBTOOL_DIR .. "/common.lua")
local className, gemLevel = POBTOOL_ARGS[1] or "Shadow", tonumber(POBTOOL_ARGS[2]) or 20
C.newBuild()

local function understood(line)
	local ok, l = pcall(itemLib.applyRange, line, 1)
	local list, extra = modLib.parseMod(ok and l or line)
	return list and (#list > 0 and not extra and "yes" or "part") or "no"
end
local function clean(line) return (line:gsub("{[^}]*}", ""):gsub("%s+$", "")) end
local out = { nodes = {}, gems = {}, uniques = {}, bases = {}, coins = {}, constants = {} }

for k, v in pairs(data.gameConstants) do
	if type(v) == "number" then out.constants[k] = v end
end

-- Passives. Distance = points from the class start; ascendancies of other classes are left out
local tree = build.spec.tree
local classId, ascend
for id, class in pairs(tree.classes) do
	if class.name == className then
		classId, ascend = id, {}
		for _, a in pairs(class.classes or class.ascendancies or {}) do ascend[a.name or a.id or ""] = true end
	end
end
if not classId then C.emit({ error = "Unknown class: " .. className }) return end
build.spec:SelectClass(classId)
local start
for _, node in pairs(build.spec.nodes) do
	if node.type == "ClassStart" and node.alloc then start = node end
end
local dist, queue = { [start] = 0 }, { start }
local head = 1
while queue[head] do
	local n = queue[head]
	head = head + 1
	for _, o in ipairs(n.linked or {}) do
		if not dist[o] and not o.ascendancyName and o.type ~= "ClassStart" then
			dist[o] = dist[n] + 1
			queue[#queue + 1] = o
		end
	end
end
for id, node in pairs(build.spec.nodes) do
	if node.dn and node.sd and #node.sd > 0 and (not node.ascendancyName or ascend[node.ascendancyName])
		and (node.type == "Notable" or node.type == "Keystone" or node.type == "Normal") then
		local lines, p = {}, {}
		for i, line in ipairs(node.sd) do
			local m = node.mods and node.mods[i]
			lines[i] = line
			p[i] = m and m.list and (m.extra and "part" or "yes") or "no"
		end
		out.nodes[#out.nodes + 1] = { id = id, name = node.dn, type = node.type, ascendancy = node.ascendancyName,
			points = dist[node], lines = lines, pob = p }
	end
end

-- Gems: text, tags and the numbers at the given gem level
for id, gem in pairs(data.gems) do
	local ge = gem.grantedEffect
	if ge and not ge.hidden and gem.name and not gem.name:find("DNT") then
		local lv = ge.levels and (ge.levels[gemLevel] or ge.levels[#ge.levels]) or {}
		local g = { id = id, name = gem.name, support = ge.support and true or false, tier = gem.Tier, tags = gem.tagString,
			text = ge.description, weapons = {}, cost = lv.cost, cooldown = lv.cooldown, uses = lv.storedUses,
			attackSpeed = lv.attackSpeedMultiplier, spirit = lv.spiritReservationFlat, castTime = ge.castTime, parts = {} }
		for w in pairs(ge.weaponTypes or {}) do g.weapons[#g.weapons + 1] = w end
		table.sort(g.weapons)
		local effects = { ge }
		for _, e in ipairs(gem.additionalGrantedEffects or {}) do effects[#effects + 1] = e end
		for _, e in ipairs(effects) do
			for _, set in ipairs(e.statSets or {}) do
				local sl = set.levels and (set.levels[gemLevel] or set.levels[#set.levels]) or {}
				local values = {}
				for _, cs in ipairs(set.constantStats or {}) do if cs[2] ~= 0 then values[cs[1]] = cs[2] end end
				for i, st in ipairs(set.stats or {}) do values[st] = values[st] or sl[i] or 1 end
				local ok, lines = pcall(data.describeStats, values, set.statDescriptionScope or "gem_stat_descriptions")
				local text = {}
				for _, l in ipairs(ok and lines or {}) do if l:match("%S") then text[#text + 1] = clean(l) end end
				local mapped, open = 0, 0
				for st in pairs(values) do
					if set.statMap and set.statMap[st] then mapped = mapped + 1 else open = open + 1 end
				end
				local elv = e.levels and (e.levels[gemLevel] or e.levels[#e.levels]) or {}
				g.parts[#g.parts + 1] = { name = set.label or e.name, multiplier = sl.baseMultiplier or elv.baseMultiplier,
					crit = sl.critChance, lines = text, mapped = mapped, unmapped = open }
			end
		end
		out.gems[#out.gems + 1] = g
	end
end

-- Uniques as items (PoB sorts out variants and implicits)
for kind, list in pairs(data.uniques) do
	for _, raw in pairs(list) do
		if type(raw) == "string" then
			local ok, item = pcall(function() return new("Item"):Item("Rarity: Unique\n" .. raw) end)
			if ok and item and item.base and kind ~= "generated" then
				local u = { name = item.title or item.name, base = item.baseName, type = item.type, lines = {}, pob = {} }
				for _, ln in ipairs({ "enchantModLines", "implicitModLines", "explicitModLines" }) do
					for _, ml in ipairs(item[ln] or {}) do
						if not ml.variantList or item:CheckModLineVariant(ml) then
							u.lines[#u.lines + 1] = clean(ml.line)
							u.pob[#u.pob + 1] = understood(clean(ml.line))
						end
					end
				end
				out.uniques[#out.uniques + 1] = u
			end
		end
	end
end
for name, b in pairs(data.itemBases) do
	if (b.type == "Dagger" or b.type == "Claw") and not b.hidden then
		local lines = {}
		for l in ((b.implicit or "") .. "\n"):gmatch("(.-)\n") do if l:match("%S") then lines[#lines + 1] = l end end
		out.bases[#out.bases + 1] = { name = b.name or name, type = b.type, lines = lines, weapon = b.weapon, level = b.req and b.req.level }
	end
end
local ok, coins = pcall(LoadModule, "Data/ModAssassinCoin")
for id, m in pairs(ok and type(coins) == "table" and coins or {}) do
	local lines = {}
	for i, l in ipairs(m) do lines[i] = clean(l) end
	out.coins[#out.coins + 1] = { name = id, type = m.type, lines = lines, pob = { understood(table.concat(lines, " ")) } }
end
local version = io.open("../.version", "r")
out.pob, out.tree, out.class = version and version:read("*l") or nil, build.spec.treeVersion, className
C.emit(out)
