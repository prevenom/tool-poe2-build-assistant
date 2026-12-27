-- What combat.py needs for a simulated fight: damage and time per use for every part of every skill, once as a normal
-- attack and once with the "with Ambushing Skills" bonuses, which PoB otherwise drops, turned into plain ones.
-- Arguments: 1 = path to the build XML, 2 = file with an item to put on first, 3 = its slot,
-- 4 and 5 = passives to take out and to add, names separated by "|" (all optional)
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])
C.wear(POBTOOL_ARGS[2], POBTOOL_ARGS[3])
local changedPassives, problem = C.respec(POBTOOL_ARGS[4], POBTOOL_ARGS[5])
if problem then C.emit({ error = problem }) return end

local cfg = build.configTab
local set = cfg.configSets and cfg.configSets[cfg.activeConfigSetId]
local TITLE = "Ambush (assistant)"

-- "15% increased Damage with Ambushing Skills" -> "15% increased Attack Damage", and what stays out
-- "30% increased Damage against High Alert Enemies": PoB drops this condition too
local ambush, alert, unused = {}, {}, {}
local function read(text)
	local alertDmg = text:match("^(%d+)%% increased Damage against High Alert Enemies$")
	local alertBonus = text:match("^(%d+)%% increased Critical Damage Bonus against High Alert Enemies$")
	if alertDmg then alert[#alert + 1] = alertDmg .. "% increased Attack Damage" end
	if alertBonus then alert[#alert + 1] = alertBonus .. "% increased Critical Damage Bonus for Attack Damage" end
	if not text:lower():find("ambush", 1, true) then return end
	local dmg = text:match("^(%d+)%% increased Damage with Ambushing Skills$")
	local crit = text:match("^(%d+)%% increased Critical Hit [Cc]hance with Ambushing Skills$")
	local bonus = text:match("^(%d+)%% increased Critical Damage Bonus with Ambushing Skills$")
	if dmg then ambush[#ambush + 1] = dmg .. "% increased Attack Damage"
	elseif crit then ambush[#ambush + 1] = crit .. "% increased Critical Hit Chance for Attacks"
	elseif bonus then ambush[#ambush + 1] = bonus .. "% increased Critical Damage Bonus for Attack Damage"
	else unused[#unused + 1] = text end
end
for _, node in pairs(build.spec.allocNodes) do
	for _, text in ipairs(node.sd or {}) do read(text) end
end
for _, node in ipairs(C.grantedNodes()) do
	for _, text in ipairs(node.sd or {}) do read(text) end
end
for _, slot in ipairs(build.itemsTab.orderedSlots) do
	local item = C.equipped(slot.slotName)
	for _, list in ipairs(item and { "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" } or {}) do
		for _, ml in ipairs(item[list] or {}) do
			read(ml.range and itemLib.applyRange(ml.line, ml.range, ml.valueScalar) or ml.line)
		end
	end
end
local notParsed = {}
for _, list in ipairs({ ambush, alert }) do
	for _, l in ipairs(list) do
		local mods, extra = modLib.parseMod(l)
		if not mods or extra then notParsed[#notParsed + 1] = l end
	end
end

local function rebuild(...)
	for i = #set.customModsList, 1, -1 do
		if set.customModsList[i].title == TITLE then table.remove(set.customModsList, i) end
	end
	local lines = {}
	for _, list in ipairs({ ... }) do for _, l in ipairs(list) do lines[#lines + 1] = l end end
	if #lines > 0 then table.insert(set.customModsList, { title = TITLE, enabled = true, text = table.concat(lines, "\n") }) end
	cfg:BuildModList()
	build.buildFlag = true
	runCallback("OnFrame")
end

local function numbers(o)
	if not o then return nil end
	local speed = o.HitSpeed or o.Speed or 0
	return { perUse = o.AverageDamage or 0, speed = speed, castRate = o.CastRate, cooldown = o.Cooldown, uses = o.StoredUses,
		cost = o.ManaCost or 0, crit = o.CritChance or 0, dps = C.dps(o), duration = o.Duration, leech = o.ManaLeechGainRate or 0,
		stun = o.HeavyStunBuildupAvg or 0 }
end

-- Stats of a stat set at the gem's level, for what PoB itself does not use
local function gemStats(statSet, level)
	local res, row = {}, statSet.levels and statSet.levels[level]
	for _, cs in ipairs(statSet.constantStats or {}) do res[cs[1]] = cs[2] end
	for i, st in ipairs(statSet.stats or {}) do res[st] = row and type(row[i]) == "number" and row[i] or 1 end
	return res
end

-- One entry per skill, with every stat set of the skill itself and of the skills it brings along (Shade Dash)
local skills = {}
for _, g in ipairs(C.skillGroups()) do
	local group = build.skillsTab.socketGroupList[g.index]
	for _, inst in ipairs(group.gemList or {}) do
		local gem = inst.gemData
		if inst.enabled ~= false and gem and not gem.grantedEffect.support then
			local s = { index = g.index, name = inst.nameSpec, group = group, inst = inst, parts = {}, supports = {} }
			for _, x in ipairs(g.gems) do if x.support and x.enabled ~= false then s.supports[#s.supports + 1] = x.name end end
			for _, effect in ipairs({ gem.grantedEffect, unpack(gem.additionalGrantedEffects or {}) }) do
				if not effect.support then
					for i, statSet in ipairs(effect.statSets or {}) do
						s.parts[#s.parts + 1] = { label = statSet.label, effect = effect, set = i, own = effect == gem.grantedEffect,
							stats = gemStats(statSet, inst.level) }
					end
				end
			end
			skills[#skills + 1] = s
		end
	end
end

local function measure(key)
	for _, s in ipairs(skills) do
		local oldMain, oldSet = s.group.mainActiveSkill, s.inst.statSet
		for _, p in ipairs(s.parts) do
			-- Which of the group's active skills this effect is
			for k, active in ipairs(s.group.displaySkillList or {}) do
				if active.activeEffect.grantedEffect == p.effect then s.group.mainActiveSkill = k; p.found = true end
			end
			if p.found then
				s.inst.statSet = { index = p.set, [p.effect.id] = p.set }
				build.mainSocketGroup = s.index
				build.buildFlag = true
				runCallback("OnFrame")
				p[key] = numbers(build.calcsTab.mainOutput)
			end
			s.group.mainActiveSkill = oldMain
		end
		s.inst.statSet = oldSet
	end
end

rebuild()
measure("normal")
local main = build.calcsTab.mainOutput
local stats = { mana = main.Mana or 0, manaRegen = main.ManaRegenRecovery or 0,
	-- How much harder than a normal monster the enemy set in PoB is to Heavy Stun
	poise = build.calcsTab.mainEnv.enemyDB:More(nil, "PoiseThreshold") }
if #ambush > 0 then rebuild(ambush) end
measure("ambush")
if #alert > 0 then
	rebuild(alert)
	measure("alert")
	rebuild(ambush, alert)
	measure("ambushAlert")
end

local out = {}
for _, s in ipairs(skills) do
	local parts = {}
	for _, p in ipairs(s.parts) do
		if p.found then parts[#parts + 1] = { label = p.label, own = p.own, stats = p.stats, normal = p.normal, ambush = p.ambush,
			alert = p.alert, ambushAlert = p.ambushAlert } end
	end
	out[#out + 1] = { name = s.name, index = s.index, supports = s.supports, parts = parts }
end
C.emit({ class = build.spec.curClassName, ascendancy = build.spec.curAscendClassName, skills = out, stats = stats,
	dualWield = (C.equipped("Weapon 1") and C.equipped("Weapon 1").weaponData and C.equipped("Weapon 2") and C.equipped("Weapon 2").weaponData) and true or false, ambushLines = ambush, alertLines = alert, changedPassives = changedPassives,
	ambushLinesNotCounted = unused, notParsed = notParsed })
