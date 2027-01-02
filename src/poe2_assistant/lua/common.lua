-- Shared helpers for the assistant's Lua scripts.
-- Run through lua_runner.py with working directory <PoB>/src.
local M = {}

M.realPrint = print

function M.readFile(path)
	local f = assert(io.open(path, "rb"))
	local s = f:read("*a")
	f:close()
	return s
end

-- Loads a build from a PoB XML file. PoB's startup messages are suppressed.
function M.loadBuild(path)
	print = function() end
	ConPrintf = function() end
	dofile("HeadlessWrapper.lua")
	loadBuildFromXML(M.readFile(path), "assistant")
	print = M.realPrint
	M.applyConfigOverlay()
end

-- A new, empty build (for a character imported for the first time)
function M.newBuild()
	print = function() end
	ConPrintf = function() end
	dofile("HeadlessWrapper.lua")
	newBuild()
	print = M.realPrint
end

-- The character's own Configuration settings (quest progress, act penalty) from quests.json,
-- laid over the build's settings without changing the build file. The file name comes in POBTOOL_CONFIG.
-- Also replaces PoB's outdated quests after Act 4 with the 1.0 list (quests_1_0.lua): PoB's entries
-- there are switched off, and the 1.0 rewards that are done are added as a Custom Modifier group.
-- Runs whenever POBTOOL_CONFIG is set, even if the file does not exist yet (then defaults apply).
M.QUESTS_1_0 = dofile(POBTOOL_DIR .. "/quests_1_0.lua")
M.QUEST_PREFIX = "q10:"
M.QUEST_BLOCK = "Quest rewards PoE2 1.0 (assistant)"

-- Acts 1 to 4 for PoB versions without quest data (data.questRewards); see quests_act1_4.lua
M.QUESTS_ACT1_4 = dofile(POBTOOL_DIR .. "/quests_act1_4.lua")

-- Value of such a quest: the character's quests.json first, then the value an older PoB saved in the build
function M.fallbackQuestValue(overlay, input, q)
	local v = overlay[q.pobKey]
	if v == nil then v = input[q.pobKey] end
	if q.options then
		return type(v) == "string" and v or "None"
	end
	if v == nil then return q.default end
	return v == true
end

-- Newer PoB versions import quest rewards as free passive nodes ("QuestFlagRewardPassive..."), exactly as the
-- character has them in game. If the build has such nodes allocated, the tool adds no quest rewards itself.
function M.isQuestNode(n)
	return n and n.stringId and n.stringId:find("^QuestFlagRewardPassive") ~= nil
end
function M.questsFromTree()
	for _, n in pairs(build.spec.allocNodes or {}) do
		if M.isQuestNode(n) then return true end
	end
	return false
end

function M.questDone(overlay, q)
	local v = overlay[M.QUEST_PREFIX .. q.id]
	if v == nil then return q.default end
	return v == true
end

function M.applyConfigOverlay()
	local p = os.getenv("POBTOOL_CONFIG")
	local overlay = {}
	if not p or p == "" then
		M.realisticConditions(overlay)
		return
	end
	local f = io.open(p, "rb")
	if f then
		local d = require("dkjson").decode(f:read("*a"))
		f:close()
		if type(d) == "table" then overlay = d end
	end
	local cfg = build.configTab
	local input = cfg.input
	for k, v in pairs(overlay) do
		if k:sub(1, #M.QUEST_PREFIX) ~= M.QUEST_PREFIX then input[k] = v end
	end
	-- PoB's quests after Act 4 do not match 1.0: switch them off
	for _, q in ipairs(data.questRewards or {}) do  -- newer PoB versions have no quest data
		if q.Act > 4 and q.useConfig ~= false then
			input["quest" .. q.Description .. q.Area .. q.Info] = q.Options and "None" or false
		end
	end
	-- 1.0 rewards that are done, as one Custom Modifier group (replaced on every run)
	local lines = {}
	local fromTree = M.questsFromTree()
	if not data.questRewards and not fromTree then
		for _, q in ipairs(M.QUESTS_ACT1_4) do
			local v = M.fallbackQuestValue(overlay, input, q)
			if q.options and v ~= "None" then
				lines[#lines + 1] = (v:gsub("\t", ""))
			elseif not q.options and v then
				lines[#lines + 1] = q.stat
			end
		end
	end
	for _, q in ipairs(fromTree and {} or M.QUESTS_1_0) do
		if M.questDone(overlay, q) then lines[#lines + 1] = q.stat end
	end
	local set = cfg.configSets and cfg.configSets[cfg.activeConfigSetId]
	if set then
		set.customModsList = set.customModsList or {}
		for i = #set.customModsList, 1, -1 do
			if set.customModsList[i].title == M.QUEST_BLOCK then table.remove(set.customModsList, i) end
		end
		if #lines > 0 then
			table.insert(set.customModsList, { title = M.QUEST_BLOCK, enabled = true, text = table.concat(lines, "\n") })
		end
	end
	cfg:BuildModList()
	build.buildFlag = true
	runCallback("OnFrame")
	M.realisticConditions(overlay)
end

-- Conditions PoB leaves off by default although they are almost always true in play.
-- "Crit Recently": if the main skill is very likely to crit within 4 seconds, nodes that only work
-- "if you haven't dealt a Critical Hit Recently" are practically never active, but PoB counts them.
-- Rule: chance of no crit in 4 s = (1 - crit chance) ^ (hits per second * 4); at 25 % or less
-- the tool switches "Have you Crit Recently?" on. quests.json can set conditionCritRecently itself.
M.CRIT_RECENTLY_MAX_NO_CRIT = 0.25
M.setByAssistant = {}
function M.realisticConditions(overlay)
	local input = build.configTab.input
	if overlay.conditionCritRecently ~= nil or input.conditionCritRecently then return end
	local calc = build.calcsTab:GetMiscCalculator()
	local ok, o = pcall(calc, { mainSocketGroup = M.mainDamageGroup(calc) })
	if not ok or type(o) ~= "table" then return end
	local crit = (o.CritChance or 0) / 100
	local hits = o.HitSpeed or o.Speed or 0
	if crit <= 0 or hits <= 0 then return end
	local noCrit = (1 - math.min(crit, 1)) ^ (hits * 4)
	if noCrit > M.CRIT_RECENTLY_MAX_NO_CRIT then
		-- Left off: passives.lua weights nodes with a "Critical Hit Recently" condition by this chance instead
		M.noCritRecently = { p = noCrit, critChance = math.floor(crit * 100 + 0.5),
			hitsPerSecond = math.floor(hits * 100 + 0.5) / 100 }
		return
	end
	input.conditionCritRecently = true
	M.setByAssistant.conditionCritRecently = { critChance = math.floor(crit * 100 + 0.5),
		hitsPerSecond = math.floor(hits * 100 + 0.5) / 100, noCritIn4sPercent = math.floor(noCrit * 100 + 0.5),
		reason = "nodes that need 'no Critical Hit recently' are practically never active" }
	build.configTab:BuildModList()
	build.buildFlag = true
	runCallback("OnFrame")
end

-- Damage per second of a calculation: the player's, or for a minion skill the minions' (PoB keeps those in
-- output.Minion; the player's own value is 0 then)
function M.dps(o)
	if not o then return 0 end
	local d = o.CombinedDPS or o.TotalDPS or 0
	if d <= 0 and o.Minion then d = o.Minion.CombinedDPS or o.Minion.TotalDPS or 0 end
	return d
end

-- Prints the result as a single JSON line after a marker (Python only reads that line)
function M.emit(tbl)
	local json = require("dkjson")
	io.stdout:write("###JSON###", json.encode(tbl), "\n")
	io.stdout:flush()
end

-- Values that matter for any character (names as in PoB's output)
M.STAT_KEYS = {
	"Life", "EnergyShield", "Mana", "Spirit", "SpiritUnreserved", "TotalEHP",
	"Armour", "Evasion", "EvadeChance", "BlockChance",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist",
	"FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap",
	"MissingFireResist", "MissingColdResist", "MissingLightningResist", "MissingChaosResist",
	"Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt",
	"PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken",
	"LightningMaximumHitTaken", "ChaosMaximumHitTaken",
	"LifeRegenRecovery", "ManaRegenRecovery",
	"LifeLeechGainRate", "ManaLeechGainRate",  -- depend on the skill: calculate with the main damage skill
	"ManaCost", "ManaPerSecondCost",           -- mana cost per use and per second of the main damage skill
}

local function round(v)
	if type(v) ~= "number" then return v end
	return math.floor(v * 10 + 0.5) / 10
end

function M.stats(o)
	local s = {}
	for _, k in ipairs(M.STAT_KEYS) do
		if o[k] ~= nil then s[k] = round(o[k]) end
	end
	s.MovementSpeed = round(((o.EffectiveMovementSpeedMod or 1) - 1) * 100)
	return s
end

-- Name of a socket group: its first active (non-support) gem
local function groupName(g, i)
	for _, gem in ipairs(g.gemList or {}) do
		local grant = gem.gemData and gem.gemData.grantedEffect
		if gem.nameSpec and gem.nameSpec ~= "" and not (grant and grant.support) then
			return gem.nameSpec
		end
	end
	return g.label ~= "" and g.label or ("Group " .. i)
end

-- Name of the main skill selected in PoB
function M.mainSkillName()
	local i = build.mainSocketGroup
	local g = i and build.skillsTab.socketGroupList[i]
	return g and groupName(g, i) or nil
end

-- All enabled socket groups with index and name
function M.skillGroups()
	local res = {}
	for i, g in ipairs(build.skillsTab.socketGroupList) do
		if g.enabled ~= false then
			local gems = {}
			for _, gem in ipairs(g.gemList or {}) do
				if gem.nameSpec and gem.nameSpec ~= "" then
					local ge = gem.gemData and gem.gemData.grantedEffect
					-- Highest gem level (up to 20) the character level allows; skill gems only
					local maxLevel
					if ge and not ge.support and ge.levels then
						for lvl = 1, math.min(20, #ge.levels) do
							local req = ge.levels[lvl].levelRequirement or 0
							if req <= (build.characterLevel or 1) then maxLevel = lvl end
						end
					end
					gems[#gems + 1] = { name = gem.nameSpec, level = gem.level, quality = gem.quality,
						enabled = gem.enabled ~= false, support = ge and ge.support or false, maxLevelForCharacter = maxLevel }
				end
			end
			-- grantedBy: the slot of the item that grants this skill (e.g. Parry from a Parrying Dagger)
			local first = g.gemList and g.gemList[1]
			local fromItem = g.sourceItem or g.source == "Default Attack" or (first and first.fromItem)
			res[#res + 1] = { index = i, name = groupName(g, i), slot = g.slot, gems = gems,
				grantedBy = fromItem and g.slot or nil }
		end
	end
	return res
end

-- Damage per skill through PoB's lightweight calculator. `extra` is passed to every call
-- (e.g. repSlotName/repItem for a trial item swap).
-- Skills an item grants ("Grants Skill: Parry"), by name
function M.grantedSkillNames(item)
	local names = {}
	local function add(line)
		local n = (line or ""):match("^Grants Skill: (.+)$")
		if n then names[(n:gsub("^Level %d+ ", ""))] = true end
	end
	for _, listName in ipairs({ "enchantModLines", "implicitModLines", "explicitModLines", "runeModLines" }) do
		for _, ml in ipairs(item and item[listName] or {}) do add(ml.line) end
	end
	-- The base type's own implicit (Parrying Dagger: "Grants Skill: Parry") is not among the item's lines
	for line in ((item and item.base and item.base.implicit) or ""):gmatch("[^\n]+") do add(line) end
	return names
end

-- Skills granted by the item in a slot that a replacement does not grant: lost with the swap.
-- An item grants skills by its lines ("Grants Skill: Parry") or by its weapon type (Dagger Stab); the latter
-- stay when the replacement is of the same type.
function M.lostGrantedSkills(slotName, newItem)
	local old = M.equipped(slotName)
	local oldLines, newLines, lost = M.grantedSkillNames(old), M.grantedSkillNames(newItem), {}
	local sameType = old and newItem and old.base and newItem.base and old.base.type == newItem.base.type
	for _, g in ipairs(M.skillGroups()) do
		if g.grantedBy == slotName and not newLines[g.name] and (oldLines[g.name] or not sameType) then
			lost[g.name] = true
		end
	end
	return lost
end

function M.dpsBySkill(calc, extra)
	local res = {}
	-- A skill the replaced item granted is gone after the swap: PoB would still calculate it
	local lost = extra and extra.repSlotName and M.lostGrantedSkills(extra.repSlotName, extra.repItem) or {}
	for _, g in ipairs(M.skillGroups()) do
		if lost[g.name] then goto continue end
		local opts = { mainSocketGroup = g.index }
		for k, v in pairs(extra or {}) do opts[k] = v end
		local ok, o = pcall(calc, opts)
		if ok and o then
			local dps = M.dps(o)
			if dps > 0 then
				res[g.name] = { dps = round(dps), hit = round(o.TotalDPS or 0), speed = round(o.Speed or 0),
					crit = round(o.CritChance or 0) }
			end
		end
		::continue::
	end
	return res
end

-- Socket group whose damage counts: the main skill selected in PoB, or the strongest
-- damage skill if the selected one deals no damage (e.g. a buff). Returns index and name.
function M.mainDamageGroup(calc)
	local best, bestDps
	for _, g in ipairs(M.skillGroups()) do
		local ok, o = pcall(calc, { mainSocketGroup = g.index })
		local dps = ok and o and M.dps(o) or 0
		if g.index == build.mainSocketGroup and dps > 0 then
			return g.index, g.name
		end
		if dps > 0 and (not bestDps or dps > bestDps) then
			best, bestDps = g, dps
		end
	end
	if best then return best.index, best.name end
	return build.mainSocketGroup, M.mainSkillName()
end

-- Settings from PoB's Configuration tab that differ from the default. PoB calculates every
-- number under these conditions, so they are the assumptions behind the results.
function M.configSettings()
	local res = {}
	local ok, varList = pcall(require, "Modules.ConfigOptions")
	if not ok then return res end
	local input = build.configTab and build.configTab.input or {}
	for _, v in ipairs(varList) do
		local val = v.var and input[v.var]
		-- Default: defaultState if given, otherwise the first entry of a list
		local default = v.defaultState
		if default == nil and v.type == "list" and v.list and v.list[1] then default = v.list[1].val end
		if val ~= nil and val ~= false and val ~= default and v.label then
			local label = v.label:gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", ""):gsub(":%s*$", "")
			if v.type == "list" and v.list then
				for _, o in ipairs(v.list) do
					if o.val == val then val = tostring(o.label):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "") end
				end
			end
			res[#res + 1] = { label = label, value = val == true and "yes" or tostring(val),
				setByAssistant = M.setByAssistant[v.var] }
		end
	end
	return res
end

-- Mechanics the build uses that PoB does not calculate (or only partly). Found by words in the
-- allocated nodes, the skill gems' descriptions and the equipped items. Where PoB has a setting for
-- the mechanic, the tool switches it on once and reports how much the main skill's damage changes:
-- 0 % means PoB counts nothing for it in this build. Ambush bonuses count with "in Stealth", but then for every hit.
M.MECHANICS = {
	{ name = "Ambush", words = { "ambush" }, setting = "conditionInStealth", settingLabel = "Are you in Stealth?" },
	{ name = "Darkness", words = { "darkness" } },
	{ name = "Shades", words = { "shade" } },
	{ name = "Stealth", words = { "stealth" }, setting = "conditionInStealth", settingLabel = "Are you in Stealth?" },
	{ name = "Jagged Edge shards", words = { "in shards" } },
	{ name = "High Alert", words = { "high alert" } },
	{ name = "Shadowcloak", words = { "shadowcloak" } },
	{ name = "Glory", words = { "glory" } },
	{ name = "Opening Blows", words = { "opening blow" }, setting = "conditionOpeningBlow", settingLabel = "Is the hit an Opening Blow?" },
}
function M.uncalculatedMechanics(mainIdx, baseDps)
	local texts = {}  -- { source, text }
	for _, n in pairs(build.spec.allocNodes or {}) do
		if not M.isQuestNode(n) then
			for _, l in ipairs(n.sd or {}) do texts[#texts + 1] = { n.dn, l } end
		end
	end
	for _, g in ipairs(build.skillsTab.socketGroupList) do
		if g.enabled ~= false then
			for _, gem in ipairs(g.gemList or {}) do
				local ge = gem.gemData and gem.gemData.grantedEffect
				if ge and gem.enabled ~= false then
					texts[#texts + 1] = { ge.name, (ge.description or "") }
				end
			end
		end
	end
	for _, slot in ipairs(build.itemsTab.orderedSlots) do
		local item = M.equipped(slot.slotName)
		if item then
			for _, list in ipairs({ item.implicitModLines or {}, item.explicitModLines or {} }) do
				for _, ml in ipairs(list) do texts[#texts + 1] = { item.name, ml.line or "" } end
			end
		end
	end
	local res, measured = {}, {}
	for _, m in ipairs(M.MECHANICS) do
		local sources, seen = {}, {}
		for _, t in ipairs(texts) do
			local low = t[2]:lower()
			for _, w in ipairs(m.words) do
				if low:find(w, 1, true) and not seen[t[1]] then
					seen[t[1]] = true
					sources[#sources + 1] = t[1]
				end
			end
		end
		if #sources > 0 then
			table.sort(sources)
			local e = { mechanic = m.name, usedBy = sources }
			local input = build.configTab.input
			if m.setting and input[m.setting] then
				e.pobSetting, e.settingOn = m.settingLabel, true
			elseif m.setting and measured[m.setting] then
				e.pobSetting, e.dpsPercentWithSetting = m.settingLabel, measured[m.setting]
			elseif m.setting and baseDps and baseDps > 0 then
				input[m.setting] = true
				build.configTab:BuildModList()
				build.buildFlag = true
				runCallback("OnFrame")
				local ok, o = pcall(build.calcsTab:GetMiscCalculator(), { mainSocketGroup = mainIdx })
				input[m.setting] = nil
				build.configTab:BuildModList()
				build.buildFlag = true
				runCallback("OnFrame")
				if ok and o then
					local dps = M.dps(o)
					e.pobSetting = m.settingLabel
					e.dpsPercentWithSetting = math.floor((dps / baseDps - 1) * 1000 + 0.5) / 10
					measured[m.setting] = e.dpsPercentWithSetting
				end
			end
			res[#res + 1] = e
		end
	end
	return res
end

-- Gem stats PoB has no mapping for (statMap): their effect is missing from every number, e.g.
-- Second Wind's "support_double_number_of_cooldown_uses" (PoB only counts its slower cooldown).
-- Stats with the value 0 are skipped. Returns { ids = {...}, lines = {...} } (lines: the gem text of
-- those stats, if PoB can describe them), or nil.
function M.unmappedStats(grantedEffect)
	local ids, seen, values = {}, {}, {}
	local scope
	for _, set in ipairs(grantedEffect and grantedEffect.statSets or {}) do
		local list = {}
		for _, cs in ipairs(set.constantStats or {}) do list[#list + 1] = { cs[1], cs[2] } end
		for _, st in ipairs(set.stats or {}) do list[#list + 1] = { st, 1 } end
		for _, e in ipairs(list) do
			local id, val = e[1], e[2]
			if set.statMap and not set.statMap[id] and not seen[id] and val ~= 0 then
				seen[id] = true
				ids[#ids + 1] = id
				values[id] = val
				scope = scope or set.statDescriptionScope
			end
		end
	end
	if #ids == 0 then return nil end
	local ok, lines = pcall(data.describeStats, values, scope or "gem_stat_descriptions")
	return { ids = ids, lines = ok and type(lines) == "table" and lines or {} }
end

-- Supports with a usage condition (e.g. "only after moving a distance"): PoB applies their bonus
-- as if the condition were always met, so their damage gain is an upper bound.
function M.hasUsageCondition(grantedEffect)
	for _, t in ipairs(grantedEffect.addSkillTypes or {}) do
		if t == SkillType.HasUsageCondition then return true end
	end
	return false
end

function M.itemSummary(item)
	if not item then return nil end
	return { name = item.name, base = item.baseName, rarity = item.rarity,
		baseLevel = item.base and item.base.req and item.base.req.level or nil,  -- level of the base type
		itemLevel = item.itemLevel,
		quality = item.quality,
		-- weapon damage per second of the item itself (changes with quality and runes, even if the name stays)
		physicalDps = item.weaponData and item.weaponData[1] and item.weaponData[1].PhysicalDPS
			and math.floor(item.weaponData[1].PhysicalDPS * 10 + 0.5) / 10 or nil,
		totalDps = item.weaponData and item.weaponData[1] and item.weaponData[1].TotalDPS
			and math.floor(item.weaponData[1].TotalDPS * 10 + 0.5) / 10 or nil }
end

function M.equipped(slotName)
	local slot = build.itemsTab.slots[slotName]
	local item = slot and slot.selItemId and build.itemsTab.items[slot.selItemId]
	return item
end

-- Mana of the main damage skill: cost, regeneration and leech per second while attacking, and the pool
function M.manaOf(o)
	return { cost = round(o.ManaPerSecondCost or 0), regen = round(o.ManaRegenRecovery or 0), leech = round(o.ManaLeechGainRate or 0),
		pool = round(o.Mana or 0) }
end

-- Missing attributes after a trial change: can "+5" attribute passives switched to another attribute close the gap?
-- opts: the options of the trial calculation, o: its result. Every step is calculated by PoB, so increased attributes
-- and what the lost attribute gave count. Nil if nothing is missing.
local ATTRIBUTES = { Str = "Strength", Dex = "Dexterity", Int = "Intelligence" }
function M.attributeSwap(calc, opts, o)
	local function missing(x, a) return math.max(0, (x["Req" .. a] or 0) - (x[a] or 0)) end
	local function total(x) return missing(x, "Str") + missing(x, "Dex") + missing(x, "Int") end
	if total(o) <= 0 then return nil end
	local byAttribute = { Str = {}, Dex = {}, Int = {} }
	for _, node in pairs(build.spec.allocNodes) do
		for a, name in pairs(ATTRIBUTES) do
			if node.isAttribute and node.dn == name then table.insert(byAttribute[a], node) end
		end
	end
	for _, list in pairs(byAttribute) do table.sort(list, function(x, y) return x.id > y.id end) end
	local removed, added, moves, points, now, blocked = {}, {}, {}, 0, o, {}
	while total(now) > 0 and points < 20 do
		local to, from
		for _, a in ipairs({ "Str", "Dex", "Int" }) do
			if missing(now, a) > 0 and (not to or missing(now, a) > missing(now, to)) then to = a end
		end
		for _, a in ipairs({ "Str", "Dex", "Int" }) do
			local spare = (now[a] or 0) - (now["Req" .. a] or 0)
			if a ~= to and #byAttribute[a] > 0 and not blocked[a] and spare > 0
				and (not from or spare > (now[from] or 0) - (now["Req" .. from] or 0)) then from = a end
		end
		if not from then break end
		local node, option = table.remove(byAttribute[from]), nil
		for _, x in ipairs(build.spec.tree.nodes[node.id].options or {}) do
			if x.dn == ATTRIBUTES[to] and not x.unlockedBy then option = x end
		end
		if not option then blocked[from] = true else
			option.allocMode = node.allocMode
			removed[node], added[option] = true, true
			local try = { removeNodes = removed, addNodes = added }
			for k, v in pairs(opts) do try[k] = v end
			local ok, x = pcall(calc, try)
			if not ok or missing(x, from) > 0 or missing(x, to) >= missing(now, to) then
				removed[node], added[option] = nil, nil
				blocked[from] = true
			else
				now, points = x, points + 1
				local key = from .. ">" .. to
				moves[key] = (moves[key] or 0) + 1
			end
		end
	end
	local list = {}
	for key, n in pairs(moves) do list[#list + 1] = { from = key:sub(1, 3), to = key:sub(5), points = n } end
	table.sort(list, function(a, b) return a.from .. a.to < b.from .. b.to end)
	return { points = points, moves = list, enough = total(now) <= 0, dps = M.dps(now), ehp = now.TotalEHP,
		stillMissing = { Str = missing(now, "Str"), Dex = missing(now, "Dex"), Int = missing(now, "Int") } }
end

-- Takes passives out of the loaded build and adds others with their path, for calculations that need the whole build.
-- Both are lists of names (or "#id") separated by "|". Returns what was changed, or nil and an error text.
function M.respec(removed, added)
	local spec, done = build.spec, {}
	local function change(names, taking)
		for name in (names or ""):gmatch("[^|]+") do
			name = name:gsub("^%s+", ""):gsub("%s+$", "")
			local id, best = tonumber(name:match("^#(%d+)$")), nil
			for nodeId, node in pairs(spec.nodes) do
				if (id and nodeId == id or not id and node.dn and node.dn:lower() == name:lower())
					and node.type ~= "ClassStart" and node.type ~= "AscendClassStart" and not M.isQuestNode(node) then
					-- The same name several times: the one that moves the fewest points
					local size = taking and node.alloc and #(node.depends or {}) or not taking and not node.alloc and node.path and node.pathDist
					if size and (not best or size < best.size or size == best.size and nodeId < best.node.id) then best = { node = node, size = size } end
				end
			end
			if not best or best.size >= 1000 then
				return "No passive named '" .. name .. "' that " .. (taking and "is allocated." or "can be allocated.")
			end
			local entry = { name = best.node.dn, points = 0, with = {}, lines = {} }
			for _, n in ipairs(taking and best.node.depends or best.node.path) do
				entry.points = entry.points + 1
				if n ~= best.node then entry.with[#entry.with + 1] = n.dn end
				for _, line in ipairs(n.isAttribute and {} or n.sd or {}) do entry.lines[#entry.lines + 1] = line end
			end
			if taking then spec:DeallocNode(best.node) else spec:AllocNode(best.node) end
			entry.removed = taking
			done[#done + 1] = entry
		end
	end
	local err = change(removed, true) or change(added, false)
	if err then return nil, err end
	if #done > 0 then
		build.buildFlag = true
		runCallback("OnFrame")
	end
	return done
end

-- Notables an item allocates (an amulet's anoint): PoB counts them, but they are not in the tree's allocNodes
function M.grantedNodes()
	local out, env = {}, build.calcsTab.mainEnv
	for id in pairs(env and env.grantedPassives or {}) do
		local node = build.spec.nodes[id] or build.spec.tree.nodes[id]
		if node and not build.spec.allocNodes[id] then out[#out + 1] = node end
	end
	table.sort(out, function(a, b) return a.id < b.id end)
	return out
end

-- Stats of a gem's stat set at a level, for what PoB itself does not use
function M.gemStats(statSet, level)
	local res, row = {}, statSet.levels and statSet.levels[level]
	for _, cs in ipairs(statSet.constantStats or {}) do res[cs[1]] = cs[2] end
	for i, st in ipairs(statSet.stats or {}) do res[st] = row and type(row[i]) == "number" and row[i] or 1 end
	return res
end

-- What PoB leaves out, as a plain modifier it always calculates: "15% increased Damage with Ambushing Skills" -> "15% increased
-- Attack Damage". Returns "ambush" or "alert" (only against High Alert Enemies) and the plain line
function M.ambushLine(text)
	local dmg = text:match("^(%d+)%% increased Damage with Ambushing Skills$")
	local crit = text:match("^(%d+)%% increased Critical Hit [Cc]hance with Ambushing Skills$")
	local bonus = text:match("^(%d+)%% increased Critical Damage Bonus with Ambushing Skills$")
	if dmg then return "ambush", dmg .. "% increased Attack Damage" end
	if crit then return "ambush", crit .. "% increased Critical Hit Chance for Attacks" end
	if bonus then return "ambush", bonus .. "% increased Critical Damage Bonus for Attack Damage" end
	dmg = text:match("^(%d+)%% increased Damage against High Alert Enemies$")
	bonus = text:match("^(%d+)%% increased Critical Damage Bonus against High Alert Enemies$")
	if dmg then return "alert", dmg .. "% increased Attack Damage" end
	if bonus then return "alert", bonus .. "% increased Critical Damage Bonus for Attack Damage" end
end

-- Every line of the build's passives and items as text; without the notables an amulet allocates if wanted
function M.buildLines(withoutGranted)
	local out = {}
	for _, node in pairs(build.spec.allocNodes) do
		for _, text in ipairs(node.sd or {}) do out[#out + 1] = text end
	end
	for _, node in ipairs(withoutGranted and {} or M.grantedNodes()) do
		for _, text in ipairs(node.sd or {}) do out[#out + 1] = text end
	end
	for _, slot in ipairs(build.itemsTab.orderedSlots) do
		local item = M.equipped(slot.slotName)
		for _, list in ipairs(item and { "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" } or {}) do
			for _, ml in ipairs(item[list] or {}) do
				out[#out + 1] = ml.range and itemLib.applyRange(ml.line, ml.range, ml.valueScalar) or ml.line
			end
		end
	end
	return out
end

-- Does PoB count this Ambush line by itself? Newer versions do while "Are you in Stealth?" is on, and then for every
-- attack; the plain form on top would count it twice
function M.countedByPob(text)
	if not build.configTab.input.conditionInStealth then return false end
	local mods, extra = modLib.parseMod(text)
	return mods ~= nil and #mods > 0 and not extra
end

-- The build's Ambush and High Alert lines as plain modifiers, and the Ambush lines that have no such form
function M.ambushLines(withoutGranted)
	local ambush, alert, unused = {}, {}, {}
	for _, text in ipairs(M.buildLines(withoutGranted)) do
		local kind, plain = M.ambushLine(text)
		if kind then
			if not M.countedByPob(text) then table.insert(kind == "ambush" and ambush or alert, plain) end
		elseif text:lower():find("ambush", 1, true) then unused[#unused + 1] = text end
	end
	return ambush, alert, unused
end

-- PoB settings a support's bonus needs that are switched off, e.g. "Have you Melee Hit Recently?" for Retreat:
-- without them PoB counts nothing, which is not the same as the support being useless
function M.offConditions(grantedEffect)
	local out, seen, input = {}, {}, build.configTab.input
	local ok, options = pcall(require, "Modules.ConfigOptions")
	for _, set in ipairs(ok and grantedEffect and grantedEffect.statSets or {}) do
		for _, mods in pairs(set.statMap or {}) do
			for _, m in ipairs(mods) do
				for _, tag in ipairs(type(m) == "table" and m or {}) do
					if tag.type == "Condition" and tag.var and not tag.neg and not seen[tag.var] then
						seen[tag.var] = true
						for _, o in ipairs(options) do
							if o.type == "check" and o.label and o.var == "condition" .. tag.var and not input[o.var] then
								out[#out + 1] = o.label:gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")
							end
						end
					end
				end
			end
		end
	end
	table.sort(out)
	return #out > 0 and out or nil
end

-- Puts an item (its text in a file) into a slot of the loaded build, for calculations that need the whole build.
-- Without a file nothing changes. As in compare_item.lua, an item without a quality line has none.
function M.wear(path, slotName)
	if not path or path == "" then return end
	local item = new("Item"):Item((M.readFile(path):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")))
	assert(item.base, "PoB could not read the item")
	if item.base.quality and not item.quality then item.quality = 0 end
	item:BuildModList()
	build.itemsTab:AddItem(item, true)
	assert(build.itemsTab.slots[slotName], "Unknown slot"):SetSelItemId(item.id)
	build.buildFlag = true
	runCallback("OnFrame")
end

return M
