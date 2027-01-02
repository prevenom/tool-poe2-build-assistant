-- Passive points: what would allocating (or removing) passives change?
-- Arguments:
--   1 = path to the build XML
--   2 = mode: "suggest" (best reachable nodes), "node" (one node by name), "power" (heat map), "respec",
--       "anoint" (every notable an amulet can allocate) or "sockets" (free jewel sockets with a good jewel in them)
--   3 = for "suggest" and "sockets": maximum number of points per path; for "node": the node's name
--   4 = for "suggest": how many nodes to return per ranking
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local mode = POBTOOL_ARGS[2] or "suggest"
local calc = build.calcsTab:GetMiscCalculator()
local mainIdx, mainName = C.mainDamageGroup(calc)
local granted = build.calcsTab.mainEnv and build.calcsTab.mainEnv.grantedPassives or {}

local function round(v)
	if type(v) ~= "number" then return v end
	return math.floor(v * 10 + 0.5) / 10
end

local KEYS = { "Life", "EnergyShield", "Mana", "TotalEHP", "Armour", "Evasion",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "Str", "Dex", "Int",
	"ManaPerSecondCost", "ManaRegenRecovery", "ManaLeechGainRate" }

-- "Have you Crit Recently?" left off (common.lua decides): nodes with a "Critical Hit Recently" condition are
-- worth their value weighted by how often the condition holds. They are calculated once without and once with
-- the condition and mixed by the chance of no crit in 4 seconds (single target; in packs crits come sooner).
local noCrit = C.noCritRecently
local CRIT_CONDITIONS = { "CritRecently", "SkillCritRecently", "CritInPast8Sec" }
local function critCondition(node)
	for _, line in ipairs(node.sd or {}) do
		local l = line:lower()
		if l:find("critical hit recently", 1, true) and not l:find("minion", 1, true) then
			return (l:find("haven't", 1, true) or l:find("have not", 1, true)) and "noCrit" or "crit"
		end
	end
end

-- Mana per second that is missing while attacking (cost minus regeneration and leech, like mana_balance in
-- tools.py); positive = the skill runs out of mana
local function gap(m) return (m.ManaPerSecondCost or 0) - (m.ManaRegenRecovery or 0) - (m.ManaLeechGainRate or 0) end

local function measureOnce(opts)
	local o = calc(opts)
	local m = { dps = C.dps(o) }
	for _, k in ipairs(KEYS) do m[k] = o[k] or 0 end
	return m
end
local function measure(override, mix)
	local opts = { mainSocketGroup = mainIdx }
	for k, v in pairs(override or {}) do opts[k] = v end
	local m = measureOnce(opts)
	if not (mix and noCrit) then return m end
	opts.conditions = CRIT_CONDITIONS
	local w = measureOnce(opts)
	for k, v in pairs(m) do m[k] = noCrit.p * v + (1 - noCrit.p) * (w[k] or 0) end
	return m
end

local base = measure()
local mixedBase
local function baseFor(mix)
	if not (mix and noCrit) then return base end
	mixedBase = mixedBase or measure(nil, true)
	return mixedBase
end

local function changes(m, b)
	b = b or base
	local res = {}
	for k, v in pairs(m) do
		local d = v - (b[k] or 0)
		if math.abs(d) >= 0.05 then res[k] = round(d) end
	end
	return res
end

local function pct(after, before)
	if not before or before == 0 then return 0 end
	return (after / before - 1) * 100
end

local function describe(node)
	return { name = node.dn, type = node.type, stats = node.sd }
end

-- Nodes along a path, without the target node itself
local function pathInfo(node)
	local attributes, named = 0, {}
	for _, p in ipairs(node.path or {}) do
		if p ~= node then
			if p.isAttribute then
				attributes = attributes + 1
			else
				named[#named + 1] = p.dn
			end
		end
	end
	return attributes, named
end

-- Conditions PoB counts as always met (or never): returned with the value so nobody plans with it blindly.
-- Kinds: critPart (weighted by how often it holds), critNever / critAlways (the assistant switched
-- "Crit Recently" on), fullLife (configuration says always on Full Life), manaShort (damage taken from mana
-- with a negative mana balance), rareUnique (only against rare and unique enemies),
-- notHit (PoB assumes you were not Hit in the last 4 seconds)
local function conditions(node)
	local out, seen, input = {}, {}, build.configTab.input
	local function add(c) if not seen[c.kind] then seen[c.kind] = true; out[#out + 1] = c end end
	local crit = critCondition(node)
	if crit and noCrit then
		local p = crit == "noCrit" and noCrit.p or 1 - noCrit.p
		add({ kind = "critPart", activePercent = math.floor(p * 100 + 0.5), critChance = noCrit.critChance,
			hitsPerSecond = noCrit.hitsPerSecond, inPacks = crit == "noCrit" and "never" or "always" })
	elseif crit and C.setByAssistant.conditionCritRecently then
		add({ kind = crit == "noCrit" and "critNever" or "critAlways" })
	end
	local manaGap = gap(base)
	for _, line in ipairs(node.sd or {}) do
		local l = line:lower()
		if l:find("full life", 1, true) and not l:find("not on full life", 1, true) and input.conditionFullLife then
			add({ kind = "fullLife" })
		end
		if l:find("taken from mana before life", 1, true) and manaGap > 0 then
			add({ kind = "manaShort", manaMissingPerSecond = round(manaGap) })
		end
		if l:find("rare", 1, true) and l:find("unique", 1, true) then add({ kind = "rareUnique" }) end
		if l:find("haven't been hit recently", 1, true) and not input.conditionBeenHitRecently then add({ kind = "notHit" }) end
	end
	return #out > 0 and out or nil
end

local function evaluate(node, override, points)
	local mix = critCondition(node) ~= nil
	local m = measure(override, mix)
	local b = baseFor(mix)
	local attributes, via = pathInfo(node)
	local r = describe(node)
	r.id = node.id
	r.ids = {}  -- the whole path including the node, for highlighting in the tree
	for _, p in ipairs(node.path or {}) do r.ids[#r.ids + 1] = p.id end
	r.points = points
	r.via = via
	r.attributeNodesOnPath = attributes
	r.change = changes(m, b)
	r.mana = C.manaOf(m)
	r.dpsPercent = round(pct(m.dps, b.dps))
	r.ehpPercent = round(pct(m.TotalEHP, b.TotalEHP))
	r.conditions = conditions(node)
	r.dpsPercentPerPoint = round(r.dpsPercent / points)
	r.ehpPercentPerPoint = round(r.ehpPercent / points)
	return r
end

-- Lists skip passives PoB reads nothing of; asked for by name, they count too (the simulated fight may rate them)
local function isCandidate(node, unread)
	return not node.alloc and (unread or node.modKey ~= "") and not granted[node.id] and not node.ascendancyName
		and not C.isQuestNode(node)  -- quest rewards cost no point and cannot be chosen
		and not node.isAttribute and node.path and node.pathDist and node.pathDist < 1000
		and (node.type == "Normal" or node.type == "Notable" or node.type == "Keystone")
end

-- Passives for Ambush, Darkness, Stealth and Shades, which PoB leaves out. Rated for ONE Hit of the main skill that
-- Ambushes with full Darkness, compared with the same Hit today: never comparable with a DPS value. The lines PoB leaves out go
-- in as plain modifiers of an extra node. nil for a build that has none of this
local ambushRater
do
	local WORDS = { "ambush", "darkness", "stealth", "high alert", "shade" }
	local c = data.gameConstants
	local function darknessOf(lines)
		local maximum, effect = 0, 0
		for _, l in ipairs(lines) do
			maximum = maximum + (tonumber(l:match("^%+(%d+) to Maximum Darkness$")) or 0)
			effect = effect + (tonumber(l:match("consuming (%d+)%% increased amount of Darkness")) or 0)
		end
		return maximum, effect
	end
	local function extraNode(lines)
		local list = new("ModList"):ModList()
		for _, l in ipairs(lines) do
			local mods, extra = modLib.parseMod(l)
			if mods and not extra then for _, m in ipairs(mods) do list:AddMod(m) end end
		end
		return { id = -1, type = "Notable", dn = "Ambush", sd = {}, modList = list }
	end
	local uses, traps, bargain = false, false, 0
	for _, g in ipairs(C.skillGroups()) do
		for _, inst in ipairs(build.skillsTab.socketGroupList[g.index].gemList or {}) do
			local ge = inst.enabled ~= false and inst.gemData and inst.gemData.grantedEffect
			local text = ge and (ge.description or ""):lower() or ""
			if text:find("stealth", 1, true) or text:find("darkness", 1, true) then uses = true end
			if text:find("%f[%a]traps?%f[%A]") then traps = true end
			for _, set in ipairs(ge and ge.statSets or {}) do
				bargain = math.max(bargain, C.gemStats(set, inst.level)["skill_buff_grants_skills_count_as_consuming_darkness_amount_+%"] or 0)
			end
		end
	end
	-- withoutGranted: the worn anoint is taken off for the comparison; plus(nodes): the calculation with these nodes added
	function ambushRater(withoutGranted, plus)
		if not uses then return nil end
		local ambush, alert = C.ambushLines(withoutGranted)
		local maxNow, effectNow = darknessOf(C.buildLines(withoutGranted))
		maxNow, effectNow = maxNow + c.BaseMaximumDarkness, effectNow + bargain
		local function more(maximum, effect) return 1 + maximum * c.BaseMoreDamagePerDarkness / 100 * (1 + effect / 100) end
		local function hit(nodes, lines, onAlert)
			local all = { unpack(ambush) }
			for _, l in ipairs(onAlert and alert or {}) do all[#all + 1] = l end
			for _, l in ipairs(lines) do all[#all + 1] = l end
			local set = { [extraNode(all)] = true }
			for n in pairs(nodes) do set[n] = true end
			return measure(plus(set)).dps
		end
		local before = {}
		-- nodes: what is added (the path); target: the passive itself. nil if it has nothing to do with these mechanics
		return function(target, nodes)
			local about, own, text = false, false, {}
			for _, l in ipairs(target.sd or {}) do
				if not traps and l:find("^Traps ") then return nil end
				local maximum, effect = darknessOf({ l })
				own = own or C.ambushLine(l) ~= nil or maximum > 0 or effect > 0
				for _, w in ipairs(WORDS) do if l:lower():find(w, 1, true) then about = true end end
			end
			if not about then return nil end
			if not own then  -- nothing of its own to rate: a gain would only come from the path
				local r = describe(target)
				r.id, r.ambushPercent, r.notRated = target.id, 0, target.sd
				return r
			end
			local lines, onAlert, sd = {}, false, {}
			for n in pairs(nodes) do
				for i, l in ipairs(n.sd or {}) do
					local kind, plain = C.ambushLine(l)
					sd[#sd + 1] = l
					if kind then
						if not C.countedByPob(l) then lines[#lines + 1] = plain end
						onAlert = onAlert or kind == "alert"
					elseif n == target and not l:find("Maximum Darkness$") and not l:find("increased amount of Darkness", 1, true) then
						local mod = n.mods and n.mods[i]
						if not mod or not mod.list or mod.extra or #mod.list == 0 then text[#text + 1] = l end
					end
				end
			end
			before[onAlert] = before[onAlert] or hit({}, {}, onAlert)
			local maximum, effect = darknessOf(sd)
			local ratio = before[onAlert] > 0 and hit(nodes, lines, onAlert) / before[onAlert] or 1
			local r = describe(target)
			r.id = target.id
			r.ambushPercent = round((ratio * more(maxNow + maximum, effectNow + effect) / more(maxNow, effectNow) - 1) * 100)
			r.onlyHighAlert = onAlert or nil
			r.notRated = #text > 0 and text or nil
			return r
		end, { darkness = maxNow, effect = effectNow }
	end
end

-- The best first, one per name and text; those without a number come last, as text only
local function ambushList(all, top)
	table.sort(all, function(a, b)
		if a.perPoint ~= b.perPoint then return a.perPoint > b.perPoint end
		if a.points ~= b.points then return (a.points or 99) < (b.points or 99) end
		if a.name ~= b.name then return a.name < b.name end
		return a.id < b.id
	end)
	local rated, texts, seen = {}, {}, {}
	for _, r in ipairs(all) do
		local key = r.name .. "|" .. table.concat(r.stats or {}, "|")
		if not seen[key] then
			seen[key] = true
			if r.ambushPercent > 0 then
				if #rated < top then rated[#rated + 1] = r end
			elseif r.notRated and #texts < top then
				texts[#texts + 1] = r
			end
		end
	end
	return rated, texts
end

local function pathOverride(node)
	local set = {}
	for _, p in ipairs(node.path) do set[p] = true end
	return { addNodes = set }
end

local result = {
	mainSkill = mainName,
	manaNow = C.manaOf(base),
	base = { dps = round(base.dps), Life = base.Life, TotalEHP = round(base.TotalEHP) },
	note = "Attribute nodes on a path are counted without a stat; in game you choose +5 Str, Dex or Int for each.",
}

if mode == "suggest" then
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 4
	local top = tonumber(POBTOOL_ARGS[4]) or 6
	local seen, all = {}, {}
	for _, node in pairs(build.spec.nodes) do
		-- Small nodes with the same name and stats are interchangeable: evaluate each kind once per distance
		local key = node.modKey .. "|" .. tostring(node.pathDist)
		if isCandidate(node) and node.pathDist <= maxPoints and not seen[key] then
			seen[key] = true
			all[#all + 1] = evaluate(node, pathOverride(node), node.pathDist)
		end
	end
	local function best(field)
		-- Deterministic order: per point, then larger total gain, then fewer points, then name
		local total = field == "dpsPercentPerPoint" and "dpsPercent" or "ehpPercent"
		table.sort(all, function(a, b)
			if a[field] ~= b[field] then return a[field] > b[field] end
			if a[total] ~= b[total] then return a[total] > b[total] end
			if a.points ~= b.points then return a.points < b.points end
			return a.name < b.name
		end)
		-- Only the best entry per name (the same small node often appears at several distances)
		local res, names = {}, {}
		for _, r in ipairs(all) do
			if #res >= top or r[field] <= 0 then break end
			if not names[r.name] then
				names[r.name] = true
				res[#res + 1] = r
			end
		end
		return res
	end
	result.maxPoints = maxPoints
	result.evaluated = #all
	result.bestForDamage = best("dpsPercentPerPoint")
	result.bestForDefence = best("ehpPercentPerPoint")
	local rate, now = ambushRater(false, function(nodes) return { addNodes = nodes } end)
	if rate then
		local found, done = {}, {}
		for _, node in pairs(build.spec.nodes) do
			local key = (node.dn or "") .. "|" .. table.concat(node.sd or {}, "|") .. "|" .. tostring(node.pathDist)
			if isCandidate(node, true) and node.pathDist <= maxPoints and not done[key] then
				done[key] = true
				local r = rate(node, pathOverride(node).addNodes)
				if r then
					r.points, r.ids = node.pathDist, {}
					for _, p in ipairs(node.path) do r.ids[#r.ids + 1] = p.id end
					r.attributeNodesOnPath, r.via = pathInfo(node)
					r.perPoint = round(r.ambushPercent / r.points)
					found[#found + 1] = r
				end
			end
		end
		result.ambush = { now = now }
		result.ambush.rated, result.ambush.textOnly = ambushList(found, top)
	end
elseif mode == "power" then
	-- Heat map: gain per point of every reachable node (path included), compact for the tree view
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 4
	local power = {}
	for _, node in pairs(build.spec.nodes) do
		if isCandidate(node) and node.pathDist <= maxPoints then
			local mix = critCondition(node) ~= nil
			local m, b = measure(pathOverride(node), mix), baseFor(mix)
			power[#power + 1] = { id = node.id, p = node.pathDist,
				d = round(pct(m.dps, b.dps) / node.pathDist), e = round(pct(m.TotalEHP, b.TotalEHP) / node.pathDist) }
		end
	end
	result.maxPoints = maxPoints
	result.power = power
elseif mode == "node" then
	-- A node is given by name, or by id as "#1234" (from the tree view)
	local name = (POBTOOL_ARGS[3] or ""):lower()
	local byId = tonumber(name:match("^#(%d+)$"))
	local closest, allocated
	for id, node in pairs(build.spec.nodes) do
		if (byId and id == byId) or (not byId and node.dn and node.dn:lower() == name) then
			if node.alloc and not granted[node.id] then
				allocated = allocated or node
			elseif isCandidate(node, true) and (not closest or node.pathDist < closest.pathDist) then
				closest = node
			end
		end
	end
	if allocated then
		-- Removing a node also removes everything that is only connected through it
		local set, count = {}, 0
		for _, d in ipairs(allocated.depends or { allocated }) do
			set[d] = true
			count = count + 1
		end
		local mix = critCondition(allocated) ~= nil
		local m, b = measure({ removeNodes = set }, mix), baseFor(mix)
		local r = describe(allocated)
		r.id = allocated.id
		r.ids = {}
		for _, d in ipairs(allocated.depends or { allocated }) do r.ids[#r.ids + 1] = d.id end
		r.allocated = true
		r.pointsFreedIfRemoved = count
		r.changeIfRemoved = changes(m, b)
		r.mana = C.manaOf(m)
		r.dpsPercentIfRemoved = round(pct(m.dps, b.dps))
		r.ehpPercentIfRemoved = round(pct(m.TotalEHP, b.TotalEHP))
		r.conditions = conditions(allocated)
		result.node = r
	elseif closest then
		result.node = evaluate(closest, pathOverride(closest), closest.pathDist)
		result.node.allocated = false
	else
		C.emit({ error = "No passive node named '" .. (POBTOOL_ARGS[3] or "") .. "' that can be allocated or is allocated. Use the exact name as shown in the passive tree." })
		return
	end
elseif mode == "respec" then
	-- What every allocated passive is worth, the best targets per point, and a respec that keeps the tree
	-- connected. Quest reward nodes (free) and ascendancy nodes are left out. Nodes whose effect PoB does not
	-- calculate (Ambush, Darkness, Stealth ...) are marked and never suggested for removal.
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 7
	-- Arguments 4-7: enemy ("map" = normal enemies, "boss" = the build's own enemy settings), weight of damage,
	-- weight of EHP, "1" to allow a lower EHP than now
	local enemy = POBTOOL_ARGS[4] == "boss" and "boss" or "map"
	local wDps = tonumber(POBTOOL_ARGS[5]) or 1
	local wEhp = tonumber(POBTOOL_ARGS[6]) or 1
	local allowEhpLoss = POBTOOL_ARGS[7] == "1"
	-- Targets that only work against rare, unique or boss enemies would always win against a boss. By default the
	-- respec is calculated against a normal enemy; the gain against the build's own enemy setting is shown as well.
	local bossDps = {}
	if enemy == "map" then
		for _, node in pairs(build.spec.nodes) do
			if isCandidate(node) and node.pathDist <= maxPoints and (node.type ~= "Normal" or node.pathDist <= 2) then
				local m = measure(pathOverride(node))
				bossDps[node.id] = round(pct(m.dps, base.dps))
			end
		end
		local input = build.configTab.input
		input.enemyIsBoss = "None"
		input.conditionEnemyRareOrUnique = false
		build.configTab:BuildModList()
		build.buildFlag = true
		runCallback("OnFrame")
		calc = build.calcsTab:GetMiscCalculator()
		mainIdx = (C.mainDamageGroup(calc))
		base = measure()
		mixedBase = nil
	end
	local UNMODELED = { "ambush", "darkness", "high alert", "stealth", "shade", "impale", "shadowcloak", "glory", "in shards" }
	-- Words of the node's modifier lines (not its name) that point to a mechanic PoB does not model;
	-- "unparsed" if PoB could not turn such a line into a modifier at all
	local function unmodeledWords(node)
		local hit, seen, unparsed = {}, {}, false
		for i, line in ipairs(node.sd or {}) do
			local l = line:lower()
			for _, w in ipairs(UNMODELED) do
				if l:find(w, 1, true) then
					if not seen[w] then seen[w] = true; hit[#hit + 1] = w end
					local mod = node.mods and node.mods[i]
					if not mod or not mod.list or mod.extra or #mod.list == 0 then unparsed = true end
				end
			end
		end
		return hit, unparsed
	end
	local baseGap = gap(base)
	local function removable(node)
		return node.alloc and not granted[node.id] and not node.ascendancyName and not node.isFreeAllocate
			and node.type ~= "ClassStart" and node.type ~= "AscendClassStart" and not C.isQuestNode(node)
	end

	-- 1. Value of each allocated node: loss when it (and what only hangs on it) is removed
	local values, byId = {}, {}
	for _, node in pairs(build.spec.nodes) do
		if removable(node) then
			local set, count = {}, 0
			for _, d in ipairs(node.depends or { node }) do
				if removable(d) then set[d] = true; count = count + 1 end
			end
			local m = measure({ removeNodes = set })
			local words, unparsed = unmodeledWords(node)
			local ids = {}
			for d in pairs(set) do ids[#ids + 1] = d.id end
			local v = { id = node.id, name = node.dn, type = node.type, stats = node.sd, points = count, removes = ids,
				leaf = count == 1, dpsPercentIfRemoved = round(pct(m.dps, base.dps)),
				ehpPercentIfRemoved = round(pct(m.TotalEHP, base.TotalEHP)),
				manaGapChangeIfRemoved = round(gap(m) - baseGap),
				chaosResistIfRemoved = round((m.ChaosResist or 0) - (base.ChaosResist or 0)) }
			if #words > 0 and (unparsed or (math.abs(v.dpsPercentIfRemoved) < 0.05 and math.abs(v.ehpPercentIfRemoved) < 0.05
				and math.abs(v.manaGapChangeIfRemoved) < 0.05)) then
				v.notCalculatedByPoB = words
			end
			values[#values + 1] = v
			byId[node.id] = v
		end
	end
	local function loss(v) return -(v.dpsPercentIfRemoved + v.ehpPercentIfRemoved) end
	table.sort(values, function(a, b)
		if loss(a) ~= loss(b) then return loss(a) < loss(b) end
		return (a.name or "") < (b.name or "")
	end)

	-- 2. Best targets per point (notables and keystones up to maxPoints away, small nodes up to 2)
	local targets, seenT = {}, {}
	for _, node in pairs(build.spec.nodes) do
		if isCandidate(node) and node.pathDist <= maxPoints and not seenT[node.modKey .. "|" .. node.pathDist]
			and (node.type ~= "Normal" or node.pathDist <= 2) then
			seenT[node.modKey .. "|" .. node.pathDist] = true
			local r = evaluate(node, pathOverride(node), node.pathDist)
			r.score = r.dpsPercentPerPoint + r.ehpPercentPerPoint
			r.bossDpsPercent = bossDps[node.id]
			if r.score > 0 then targets[#targets + 1] = r end
		end
	end
	table.sort(targets, function(a, b) return a.score > b.score end)

	-- Connected? Every allocated tree node must reach the class start through allocated nodes
	local function connected(removed, added)
		local start
		for _, n in pairs(build.spec.nodes) do
			if n.type == "ClassStart" and n.alloc then start = n end
		end
		if not start then return true end
		local function on(n)
			if removed[n] then return false end
			return (n.alloc or added[n]) and not n.ascendancyName and not n.isFreeAllocate and not C.isQuestNode(n)
		end
		local seen, queue = { [start] = true }, { start }
		while #queue > 0 do
			local n = table.remove(queue)
			for _, o in ipairs(n.linked or {}) do
				if not seen[o] and on(o) then seen[o] = true; queue[#queue + 1] = o end
			end
		end
		for _, n in pairs(build.spec.nodes) do
			if on(n) and n.type ~= "ClassStart" and not seen[n] then return false end
		end
		return true
	end

	-- 3. Respec: prune k points of the cheapest nodes or branches that PoB calculates, then fill the freed
	-- points greedily with the target that adds the most per point on top of what is chosen so far.
	-- Tried for several k; the best result wins. The mana balance may not end up below zero, or, if it already is,
	-- by more than 1 per second worse than today's.
	local manaShort = baseGap > 0
	local maxGapWorse = math.max(-baseGap, 0) + 1
	local units = {}
	for _, v in ipairs(values) do
		if not v.notCalculatedByPoB and loss(v) / v.points < 1.0 and v.manaGapChangeIfRemoved <= maxGapWorse then
			local ok = true
			for _, id in ipairs(v.removes) do
				local n = build.spec.nodes[id]
				local w = byId[id]
				if (w and w.notCalculatedByPoB) or (n and n.type == "Keystone") then ok = false end
			end
			if ok then units[#units + 1] = v end
		end
	end
	table.sort(units, function(a, b) return loss(a) / a.points < loss(b) / b.points end)
	-- With a negative mana balance, "damage taken from mana before life" counts on a mana pool that is
	-- rarely full in a fight: such targets are left out of the respec (still listed as targets)
	local function mindOverMatter(t)
		for _, line in ipairs(t.stats or {}) do
			if line:lower():find("taken from mana before life", 1, true) then return true end
		end
		return false
	end
	local pool = {}
	for _, t in ipairs(targets) do
		if #pool >= 15 then break end
		if manaShort and mindOverMatter(t) then
			t.unreliableWithManaShortage = true
		else
			pool[#pool + 1] = t
		end
	end

	-- A target with a "Critical Hit Recently" condition is weighted like in the suggestions. Then every result is
	-- calculated with and without the condition and mixed, and so is the reference, so all scores stay comparable.
	local mixAll = false
	if noCrit then
		for _, t in ipairs(pool) do
			if critCondition(build.spec.nodes[t.id]) then mixAll = true; break end
		end
	end
	local ref = baseFor(mixAll)
	local refGap = gap(ref)
	local function manaOk(o) return gap(o) <= math.max(refGap, 0) + 1 end
	-- Score: weighted logarithms of the damage and EHP ratios (stable for large changes; 1:1 by default)
	local function score(o)
		local d = C.dps(o) / math.max(ref.dps, 1e-9)
		local e = (o.TotalEHP or 0) / math.max(ref.TotalEHP or 0, 1e-9)
		if d <= 0 or e <= 0 then return -1e9 end
		return 100 * (wDps * math.log(d) + wEhp * math.log(e))
	end
	-- EHP may not drop below today's unless allowed
	local function ehpOk(o) return allowEhpLoss or (o.TotalEHP or 0) >= (ref.TotalEHP or 0) - 0.5 end
	local function run(removed, added)
		local o = calc({ mainSocketGroup = mainIdx, removeNodes = removed, addNodes = added })
		if not mixAll then return o end
		local w = calc({ mainSocketGroup = mainIdx, removeNodes = removed, addNodes = added, conditions = CRIT_CONDITIONS })
		local mixed = setmetatable({}, { __index = o })
		mixed.CombinedDPS = noCrit.p * C.dps(o) + (1 - noCrit.p) * C.dps(w)  -- read back through C.dps
		for _, k in ipairs({ "TotalEHP", "ManaPerSecondCost", "ManaRegenRecovery", "ManaLeechGainRate", "Mana" }) do
			if type(o[k]) == "number" then mixed[k] = noCrit.p * o[k] + (1 - noCrit.p) * (w[k] or 0) end
		end
		return mixed
	end
	local function allocatedAfter(n, removed, added)
		return (n.alloc and not removed[n]) or added[n]
	end

	local best, tried = nil, {}
	for _, k in ipairs({ 3, 6, 10, 16 }) do
		-- prune
		local removed, names, freed = {}, {}, 0
		for _, u in ipairs(units) do
			if freed >= k then break end
			-- a unit only goes if the rest of the tree stays connected without it
			local try, fresh = {}, 0
			for n in pairs(removed) do try[n] = true end
			for _, id in ipairs(u.removes) do
				local n = build.spec.nodes[id]
				if not try[n] then try[n] = true; fresh = fresh + 1 end
			end
			if fresh > 0 and connected(try, {}) then
				removed = try
				freed = freed + fresh
				names[#names + 1] = u.name .. (fresh > 1 and (" (" .. fresh .. " points)") or "")
			end
		end
		if freed > 0 then
			-- fill
			local added, chosen, free = {}, {}, freed
			local current = run(removed, added)
			while true do
				local pick, pickSet, pickCost, pickO, pickGain
				for _, t in ipairs(pool) do
					local node = build.spec.nodes[t.id]
					if not allocatedAfter(node, removed, added) then
						local cost, set = 0, {}
						for _, p in ipairs(node.path or {}) do
							if not allocatedAfter(p, removed, added) then cost = cost + 1; set[p] = true end
						end
						if cost > 0 and cost <= free then
							local tr, ta = {}, {}
							for n in pairs(removed) do if not set[n] then tr[n] = true end end
							for n in pairs(added) do ta[n] = true end
							for n in pairs(set) do if not n.alloc then ta[n] = true end end
							local o = run(tr, ta)
							local gain = (score(o) - score(current)) / cost
							if gain > 0 and (not pickGain or gain > pickGain) and manaOk(o) and ehpOk(o)
								and connected(tr, ta) then
								pick, pickSet, pickCost, pickO, pickGain = t, { removed = tr, added = ta }, cost, o, gain
							end
						end
					end
				end
				if not pick then break end
				removed, added, current = pickSet.removed, pickSet.added, pickO
				free = free - pickCost
				chosen[#chosen + 1] = { name = pick.name, points = pickCost, conditions = pick.conditions }
			end
			local cnames = {}
			for _, c in ipairs(chosen) do cnames[#cnames + 1] = c.name end
			tried[#tried + 1] = { k = k, freed = freed, pruned = names, added = cnames, left = free,
				total = round(score(current)), connected = connected(removed, added), manaGap = round(gap(current)) }
			if #chosen > 0 and connected(removed, added) and manaOk(current) and ehpOk(current) then
				local total = score(current)
				if total > 0 and (not best or total > best.total) then
					best = { total = total, k = k, removeNames = names, add = chosen, o = current, free = free, removed = removed }
				end
			end
		end
	end
	local plan = { remove = {}, add = {}, tried = tried }
	if best then
		local o = best.o
		plan.remove = best.removeNames
		plan.add = best.add
		plan.pointsLeftOver = best.free
		plan.prunedPoints = best.k
		plan.dpsPercent = round(pct(C.dps(o), ref.dps))
		plan.ehpPercent = round(pct(o.TotalEHP or 0, ref.TotalEHP))
		plan.resistances = { o.FireResist, o.ColdResist, o.LightningResist, o.ChaosResist }
		plan.manaBalanceChange = round(refGap - gap(o))
		plan.resistancesMissing = { o.MissingFireResist or 0, o.MissingColdResist or 0, o.MissingLightningResist or 0 }
	end

	local unmodeled = {}
	for _, v in ipairs(values) do if v.notCalculatedByPoB then unmodeled[#unmodeled + 1] = v end end
	local least = {}
	for _, v in ipairs(values) do
		if not v.notCalculatedByPoB and #least < 10 then least[#least + 1] = v end
	end
	result.allocatedEvaluated = #values
	result.leastValuable = least
	result.notCalculatedByPoB = unmodeled
	result.bestTargets = {}
	for i = 1, math.min(10, #targets) do result.bestTargets[i] = targets[i] end
	result.respec = plan
	result.manaBalance = round(-baseGap)
	result.maxPoints = maxPoints
	result.enemy = enemy
	result.weights = { dps = wDps, ehp = wEhp }
	result.allowEhpLoss = allowEhpLoss
elseif mode == "anoint" then
	-- Compared with the worn amulet without its anoint, so the worn one stands in the same list
	local amulet = C.equipped("Amulet")
	if not amulet then
		C.emit({ error = "No amulet is equipped." })
		return
	end
	local copy, worn = new("Item"):Item(amulet:BuildRaw()), nil
	for i = #copy.enchantModLines, 1, -1 do
		local name = copy.enchantModLines[i].line:match("^Allocates (.+)$")
		if name then
			worn = name
			table.remove(copy.enchantModLines, i)
		end
	end
	copy:BuildModList()
	local function with(nodes) return worn and { repSlotName = "Amulet", repItem = copy, addNodes = nodes } or { addNodes = nodes } end
	local bare, bareMixed = measure(with(nil)), nil
	-- "Ire" -> "Diluted Liquid Ire"
	local emotions = {}
	for _, name in pairs(data.currencyNames or LoadModule("Data/CurrencyNames")) do
		local short = type(name) == "string" and not name:find("^Ancient") and name:match("Liquid (%a+)$")
		if short then emotions[short] = name end
	end
	local all, found = {}, {}
	local rate, now = ambushRater(true, with)
	for id, treeNode in pairs(build.spec.tree.nodes) do
		local node = build.spec.nodes[id] or treeNode
		local isWorn = worn and node.dn and node.dn:lower() == worn:lower()
		if treeNode.recipe and #treeNode.recipe > 0 and node.type == "Notable" and (isWorn or not granted[id]) and not node.alloc then
			local mix = critCondition(node) ~= nil
			local m, b = measure(with({ [node] = true }), mix), bare
			if mix and noCrit then
				bareMixed = bareMixed or measure(with(nil), true)
				b = bareMixed
			end
			local r = describe(node)
			r.id = id
			r.worn = isWorn or nil
			r.dpsPercent, r.ehpPercent = round(pct(m.dps, b.dps)), round(pct(m.TotalEHP, b.TotalEHP))
			r.change = changes(m, b)
			r.conditions = conditions(node)
			r.points = node.pathDist and node.pathDist < 1000 and node.pathDist or nil  -- to allocate it in the tree instead
			r.emotions = {}
			for i, e in ipairs(treeNode.recipe) do r.emotions[i] = emotions[e] or e end
			local a = rate and rate(node, { [node] = true })
			if a then
				a.emotions, a.worn, a.perPoint = r.emotions, r.worn, a.ambushPercent
				found[#found + 1] = a
			end
			all[#all + 1] = r
		end
	end
	local function best(value)
		table.sort(all, function(a, b)
			if value(a) ~= value(b) then return value(a) > value(b) end
			return a.name < b.name
		end)
		local res, names = {}, {}
		for _, r in ipairs(all) do
			if #res >= 8 or value(r) <= 0 then break end
			if not names[r.name] then names[r.name] = true; res[#res + 1] = r end
		end
		return res
	end
	for _, r in ipairs(all) do if r.worn then result.worn = r end end
	if rate then
		result.ambush = { now = now }
		result.ambush.rated, result.ambush.textOnly = ambushList(found, 6)
	end
	result.wornName = worn
	result.evaluated = #all
	result.bestForDamage = best(function(r) return r.dpsPercent end)
	result.bestForDefence = best(function(r) return r.ehpPercent end)
	result.bestForBoth = best(function(r) return math.min(r.dpsPercent, r.ehpPercent) > 0 and r.dpsPercent + r.ehpPercent or 0 end)
	result.note = nil
elseif mode == "sockets" then
	-- An empty socket is worth what its jewel is worth. The jewel here: of the modifiers a rare Ruby, Emerald or
	-- Sapphire can have, the three with the highest gain (at most two prefixes and two suffixes), at average rolls
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 4
	local sockets = {}
	for id, node in pairs(build.spec.nodes) do
		local slotName = "Jewel " .. id
		if node.type == "Socket" and not node.ascendancyName and build.itemsTab.slots[slotName] and not C.equipped(slotName)
			and (node.alloc or node.path and node.pathDist and node.pathDist <= maxPoints) then
			sockets[#sockets + 1] = { id = id, node = node, slot = slotName, points = node.alloc and 0 or node.pathDist }
		end
	end
	table.sort(sockets, function(a, b) if a.points ~= b.points then return a.points < b.points end return a.id < b.id end)
	local function jewel(baseName, lines)
		local item = new("Item"):Item("Rarity: RARE\nTest Jewel\n" .. baseName .. "\nItem Level: 80\nImplicits: 0\n" .. table.concat(lines, "\n"))
		item:BuildModList()
		return item
	end
	local function put(socket, item)
		local o = socket.points > 0 and pathOverride(socket.node) or {}
		o.repSlotName, o.repItem = socket.slot, item
		return o
	end
	local function bestJewel(field)
		local first, top = sockets[1], nil
		local empty = measure(first.points > 0 and pathOverride(first.node) or nil)
		for _, baseName in ipairs({ "Ruby", "Emerald", "Sapphire" }) do
			local blank, mods = jewel(baseName, {}), {}
			for id, mod in pairs(blank.affixes or {}) do
				if (mod.type == "Prefix" or mod.type == "Suffix") and blank:GetModSpawnWeight(mod) > 0 then
					local lines = {}
					for i, line in ipairs(mod) do lines[i] = itemLib.applyRange(line, 0.5) end
					local m = measure(put(first, jewel(baseName, lines)))
					local gain = pct(m[field], empty[field])
					-- Damage taken from mana does not help while the main skill already runs out of mana
					if gap(base) > 0 and table.concat(lines, " "):find("taken from Mana before Life", 1, true) then gain = 0 end
					if gain > 0.05 then mods[#mods + 1] = { id = id, type = mod.type, group = mod.group, lines = lines, gain = gain } end
				end
			end
			table.sort(mods, function(a, b) if a.gain ~= b.gain then return a.gain > b.gain end return a.id < b.id end)
			local used, groups, lines, count = { Prefix = 0, Suffix = 0 }, {}, {}, 0
			for _, x in ipairs(mods) do
				if count < 3 and used[x.type] < 2 and not groups[x.group or x.id] then
					used[x.type], groups[x.group or x.id], count = used[x.type] + 1, true, count + 1
					for _, l in ipairs(x.lines) do lines[#lines + 1] = l end
				end
			end
			if count > 0 then
				local item = jewel(baseName, lines)
				local m = measure(put(first, item))
				if not top or m[field] > top.value then top = { value = m[field], base = baseName, lines = lines, item = item } end
			end
		end
		return top
	end
	-- Sockets have no name: the nearest notable tells where they are
	local function near(node)
		local best, bd
		for _, n in pairs(build.spec.nodes) do
			if (n.type == "Notable" or n.type == "Keystone") and not n.ascendancyName and n.x and node.x then
				local d = (n.x - node.x) ^ 2 + (n.y - node.y) ^ 2
				if not bd or d < bd then best, bd = n, d end
			end
		end
		return best and best.dn or nil
	end
	result.maxPoints = maxPoints
	result.sockets = {}
	if #sockets > 0 then
		local jewels = { damage = bestJewel("dps"), defence = bestJewel("TotalEHP") }
		for k, j in pairs(jewels) do result[k .. "Jewel"] = { base = j.base, lines = j.lines } end
		for i = 1, math.min(5, #sockets) do
			local s = sockets[i]
			local r = { id = s.id, ids = {}, near = near(s.node), points = s.points, allocated = s.points == 0 }
			for _, p in ipairs(s.points > 0 and s.node.path or {}) do r.ids[#r.ids + 1] = p.id end
			for k, j in pairs(jewels) do
				if build.itemsTab:IsItemValidForSlot(j.item, s.slot) then
					local m = measure(put(s, j.item))
					r[k] = { dpsPercent = round(pct(m.dps, base.dps)), ehpPercent = round(pct(m.TotalEHP, base.TotalEHP)) }
				end
			end
			result.sockets[i] = r
		end
	end
	result.note = nil
else
	C.emit({ error = "Unknown mode: " .. tostring(mode) })
	return
end

C.emit(result)
