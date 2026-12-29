-- Support gem options for one skill: what each current support is worth, which other
-- supports would add the most, and the best swap for the weakest current support.
-- Arguments: 1 = path to the build XML, 2 = skill name (optional, default: main damage skill),
--            3 = how many candidates to return, 4 = highest gem tier to consider (optional),
--            5 = mode: "zero" lists the supports of every damage skill that add no damage,
--            6 = extra support sockets to fill (optional): the best combination is built step by step,
--                and supports that add no damage are replaced first
--            mode "mana": supports that improve the mana balance of the main damage skill when added to
--                any skill (e.g. a Spirit support on a persistent buff while Spirit is free)
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local top = tonumber(POBTOOL_ARGS[3]) or 6
local maxTier = tonumber(POBTOOL_ARGS[4])
local mode = POBTOOL_ARGS[5] or ""
local extraSockets = math.max(0, math.min(5, tonumber(POBTOOL_ARGS[6]) or 0))

if mode == "zero" then
	-- Supports whose removal changes the skill's damage by less than 0.05 %
	local res = {}
	for _, sg in ipairs(C.skillGroups()) do
		local g = build.skillsTab.socketGroupList[sg.index]
		local function d()
			build.mainSocketGroup = sg.index
			build.buildFlag = true
			runCallback("OnFrame")
			local o = build.calcsTab.mainOutput
			return C.dps(o)
		end
		local base = d()
		if base > 0 then
			for _, gem in ipairs(g.gemList or {}) do
				local ge = gem.gemData and gem.gemData.grantedEffect
				if ge and ge.support and gem.enabled ~= false then
					gem.enabled = false
					local without = d()
					gem.enabled = true
					if math.abs(without / base - 1) < 0.0005 then
						res[#res + 1] = { skill = sg.name, support = gem.nameSpec, notCalculated = C.unmappedStats(ge),
							settingOff = C.offConditions(ge) }
					end
				end
			end
			d()
		end
	end
	-- Supports PoB does not apply to any active skill of their group (they do nothing there)
	local notApplying = {}
	for _, sg in ipairs(C.skillGroups()) do
		local g = build.skillsTab.socketGroupList[sg.index]
		local actives = g.displaySkillList or {}
		for _, gem in ipairs(g.gemList or {}) do
			local ge = gem.gemData and gem.gemData.grantedEffect
			if ge and ge.support and gem.enabled ~= false and #actives > 0 then
				local fits = false
				for _, a in ipairs(actives) do
					if calcLib.canGrantedEffectSupportActiveSkill(ge, a) then fits = true end
				end
				if not fits then notApplying[#notApplying + 1] = { skill = sg.name, support = gem.nameSpec } end
			end
		end
	end
	C.emit({ supportsWithoutDamage = res, supportsNotApplying = notApplying })
	return
end
if mode == "mana" then
	local calc0 = build.calcsTab:GetMiscCalculator()
	local mainIdx, mainName = C.mainDamageGroup(calc0)
	local function measure()
		build.mainSocketGroup = mainIdx
		build.buildFlag = true
		runCallback("OnFrame")
		local o = build.calcsTab.mainOutput
		return { dps = C.dps(o), regen = o.ManaRegenRecovery or 0, cost = o.ManaPerSecondCost or 0,
			leech = o.ManaLeechGainRate or 0, spirit = o.SpiritUnreserved or 0, life = o.LifePerSecondCost or 0,
			lifeRegen = o.LifeRegenRecovery or 0 }
	end
	local function r1(v) return math.floor(v * 10 + 0.5) / 10 end
	local base = measure()
	local res = {}
	-- Only supports whose description mentions mana: the others cannot change the balance
	local pool = {}
	for _, gemData in pairs(data.gems) do
		local ge = gemData.grantedEffect
		if ge and ge.support and not ge.legacy and not ge.hidden and gemData.Tier and gemData.Tier > 0
			and (ge.description or ""):lower():find("mana", 1, true) then
			pool[#pool + 1] = gemData
		end
	end
	local function newGem(gemData)
		return { nameSpec = gemData.name, gemId = gemData.id, skillId = gemData.grantedEffectId,
			level = gemData.naturalMaxLevel or 1, quality = 0, enabled = true,
			enableGlobal1 = true, enableGlobal2 = false, count = 1,
			statSet = { index = 1 }, statSetCalcs = { index = 1 }, corruptLevel = 0 }
	end
	-- Adds the support to the group (optionally with one current support switched off), measures, undoes
	local function trial(g, gemData, disable)
		table.insert(g.gemList, newGem(gemData))
		if disable then disable.enabled = false end
		build.skillsTab:ProcessSocketGroup(g)
		local ok, m = pcall(measure)
		table.remove(g.gemList)
		if disable then disable.enabled = true end
		build.skillsTab:ProcessSocketGroup(g)
		return ok and m or nil
	end
	local function helps(m)
		return m and m.spirit >= 0 and ((m.regen - base.regen) - (m.cost - base.cost) >= 1 or m.leech - base.leech >= 1)
	end
	local function dpsPct(m) return base.dps > 0 and r1((m.dps / base.dps - 1) * 100) or 0 end
	for _, sg in ipairs(C.skillGroups()) do
		local g = build.skillsTab.socketGroupList[sg.index]
		local active = g.displaySkillList and g.displaySkillList[1]
		local have, supports = {}, {}
		for _, gem in ipairs(g.gemList or {}) do
			if gem.gemData then have[gem.gemData.name] = true end
			local ge = gem.gemData and gem.gemData.grantedEffect
			if ge and ge.support and gem.enabled ~= false then supports[#supports + 1] = gem end
		end
		if active then
			for _, gemData in ipairs(pool) do
				if not have[gemData.name] and calcLib.canGrantedEffectSupportActiveSkill(gemData.grantedEffect, active) then
					local m = trial(g, gemData)
					if helps(m) and dpsPct(m) > -0.5 then
						local e = { support = gemData.name, tier = gemData.Tier, inSkill = sg.name,
							spiritLeft = r1(m.spirit), regenerationChange = r1(m.regen - base.regen), costChange = r1(m.cost - base.cost),
							leechWhileHittingChange = r1(m.leech - base.leech), dpsPercent = dpsPct(m),
							lifeCostPerSecondChange = r1(m.life - base.life), usedSupports = #supports }
						-- Paying with life faster than it regenerates drains life
						e.drainsLife = e.lifeCostPerSecondChange > 0 and e.lifeCostPerSecondChange > base.lifeRegen or nil
						-- If no socket is free: the current support whose replacement costs the least damage
						local bestSwap
						for _, cur in ipairs(supports) do
							local sm = trial(g, gemData, cur)
							if helps(sm) and (not bestSwap or sm.dps > bestSwap.dps) then
								bestSwap = { replaces = cur.nameSpec, dps = sm.dps, dpsPercent = dpsPct(sm),
									regenerationChange = r1(sm.regen - base.regen), costChange = r1(sm.cost - base.cost),
									leechWhileHittingChange = r1(sm.leech - base.leech) }
							end
						end
						if bestSwap then bestSwap.dps = nil; e.orSwap = bestSwap end
						res[#res + 1] = e
					end
				end
			end
		end
	end
	local final = measure()
	if math.abs(final.dps - base.dps) > 0.5 then
		C.emit({ error = "Internal check failed: the trial supports were not undone." })
		return
	end
	-- Supports that drain life go last; the rest by their gain in regeneration minus cost
	table.sort(res, function(a, b)
		if (a.drainsLife or false) ~= (b.drainsLife or false) then return not a.drainsLife end
		return (a.regenerationChange - a.costChange) > (b.regenerationChange - b.costChange) end)
	C.emit({ mainSkill = mainName, spiritFree = r1(base.spirit), lifeRegeneration = r1(base.lifeRegen), regeneration = r1(base.regen), cost = r1(base.cost),
		leechWhileHitting = r1(base.leech), balance = r1(base.regen - base.cost), options = res })
	return
end
local calc = build.calcsTab:GetMiscCalculator()
local idx, skillName = C.mainDamageGroup(calc)
local wanted = POBTOOL_ARGS[2]
if wanted and wanted ~= "" then
	idx = nil
	for _, g in ipairs(C.skillGroups()) do
		if g.name:lower() == wanted:lower() then idx, skillName = g.index, g.name end
	end
	if not idx then
		C.emit({ error = "No enabled skill named '" .. wanted .. "' in this build." })
		return
	end
end

local group = build.skillsTab.socketGroupList[idx]
local function round(v) return math.floor(v * 10 + 0.5) / 10 end
local lastMana, lastBalance

-- Full recalculation (gem changes need it; the lightweight calculator keeps the old skill setup)
local function dps()
	build.mainSocketGroup = idx
	build.buildFlag = true
	runCallback("OnFrame")
	local o = build.calcsTab.mainOutput
	lastMana = o.ManaPerSecondCost  -- mana cost per second of this setup
	lastBalance = C.manaOf(o)
	return C.dps(o)
end

local base = dps()
local baseMana, baseBalance = lastMana, lastBalance
if base <= 0 then
	-- No damage to rate by: list the supports PoB allows for this skill (any part of it, e.g. a triggered
	-- attack), with their description and the part they apply to
	local actives = group.displaySkillList or {}
	local function partsFor(ge)
		local parts, seenPart = {}, {}
		for _, a in ipairs(actives) do
			local n = a.activeEffect.grantedEffect.name
			if not seenPart[n] and calcLib.canGrantedEffectSupportActiveSkill(ge, a) then
				seenPart[n] = true
				parts[#parts + 1] = n
			end
		end
		return parts
	end
	local allowed, current, seen = {}, {}, {}
	for _, gem in ipairs(group.gemList or {}) do
		local ge = gem.gemData and gem.gemData.grantedEffect
		if ge and ge.support then
			local parts = partsFor(ge)
			current[#current + 1] = { name = gem.nameSpec, enabled = gem.enabled ~= false, appliesTo = parts,
				notCalculated = C.unmappedStats(ge) }
			seen[gem.gemData.name] = true
		end
	end
	for _, gemData in pairs(data.gems) do
		local ge = gemData.grantedEffect
		if ge and ge.support and not ge.legacy and not ge.hidden and gemData.Tier and gemData.Tier > 0 and not seen[gemData.name] then
			seen[gemData.name] = true
			local parts = partsFor(ge)
			if #parts > 0 then
				allowed[#allowed + 1] = { name = gemData.name, tier = gemData.Tier, description = ge.description, appliesTo = parts,
					notCalculated = C.unmappedStats(ge) }
			end
		end
	end
	table.sort(allowed, function(a, b) return a.name < b.name end)
	C.emit({ error = "'" .. skillName .. "' deals no damage in PoB, so supports cannot be rated by damage.",
		noDamage = true, skill = skillName, currentSupports = current, allowedSupports = allowed,
		config = C.configSettings() })
	return
end
local activeSkill = group.displaySkillList and group.displaySkillList[1]
if not activeSkill then
	C.emit({ error = "PoB has no active skill for '" .. skillName .. "'." })
	return
end

local function pct(v) return round((v / base - 1) * 100) end

local function isSupport(gem)
	return gem.gemData and gem.gemData.grantedEffect and gem.gemData.grantedEffect.support
end

local function families(grantedEffect)
	local set = {}
	for _, f in ipairs(grantedEffect.gemFamily or {}) do set[f] = true end
	return set
end

-- Lineage supports used in other skills: PoB allows one copy of each lineage support (MaxLineageCount,
-- more with modifiers such as "an additional copy of each lineage support gem"). Normal supports can be
-- socketed in several skills, so they are not reported.
local usedIn = {}
for i, g in ipairs(build.skillsTab.socketGroupList) do
	if i ~= idx and g.enabled ~= false then
		for _, gem in ipairs(g.gemList or {}) do
			if isSupport(gem) and gem.gemData.grantedEffect.isLineage then
				local id = gem.gemData.grantedEffect.id
				usedIn[id] = usedIn[id] or {}
				table.insert(usedIn[id], (g.gemList[1] and g.gemList[1].nameSpec) or ("Group " .. i))
			end
		end
	end
end

-- 1. Value of each current support: damage lost when it is switched off
local current, inGroup = {}, {}
for _, gem in ipairs(group.gemList) do
	if isSupport(gem) and gem.enabled ~= false then
		inGroup[gem.gemData.grantedEffect.id] = true
		gem.enabled = false
		local without = dps()
		local manaWithout = lastMana
		gem.enabled = true
		current[#current + 1] = { name = gem.nameSpec, gem = gem, tier = gem.gemData.Tier, dpsPercentIfRemoved = pct(without),
			manaPerSecondIfRemoved = manaWithout and round(manaWithout) or nil,
			notCalculated = C.unmappedStats(gem.gemData.grantedEffect), settingOff = C.offConditions(gem.gemData.grantedEffect) }
	end
end
dps()
table.sort(current, function(a, b) return a.dpsPercentIfRemoved > b.dpsPercentIfRemoved end)  -- weakest first

-- 2. Value of each compatible support that is not in the group yet
local function newGem(gemData)
	return {
		nameSpec = gemData.name, gemId = gemData.id, skillId = gemData.grantedEffectId,
		level = gemData.naturalMaxLevel or 1, quality = 0, enabled = true,
		enableGlobal1 = true, enableGlobal2 = false, count = 1,
		statSet = { index = 1 }, statSetCalcs = { index = 1 }, corruptLevel = 0,
	}
end

local function tryWith(gemData, disable)
	local gem = newGem(gemData)
	table.insert(group.gemList, gem)
	if disable then disable.enabled = false end
	build.skillsTab:ProcessSocketGroup(group)
	local ok, v = pcall(dps)
	local mana, balance = lastMana, lastBalance
	table.remove(group.gemList)
	if disable then disable.enabled = true end
	build.skillsTab:ProcessSocketGroup(group)
	return ok and v or nil, mana and round(mana) or nil, balance
end

local candidates, behindSetting = {}, {}
local seenName, evaluated = {}, 0
for _, gemData in pairs(data.gems) do
	local ge = gemData.grantedEffect
	if ge and ge.support and not ge.legacy and not ge.hidden and not inGroup[ge.id] and not seenName[gemData.name]
		and calcLib.canGrantedEffectSupportActiveSkill(ge, activeSkill)
		and (not maxTier or not gemData.Tier or gemData.Tier == 0 or gemData.Tier <= maxTier) then
		seenName[gemData.name] = true
		evaluated = evaluated + 1
		local v, mana, balance = tryWith(gemData)
		if v and v > base * 1.001 then
			local sameFamily
			local fam = families(ge)
			for _, c in ipairs(current) do
				for f in pairs(families(c.gem.gemData.grantedEffect)) do
					if fam[f] then sameFamily = c.name end
				end
			end
			candidates[#candidates + 1] = {
				name = gemData.name, gemData = gemData, tier = gemData.Tier,
				usageCondition = C.hasUsageCondition(ge) and ge.description or nil,
				dpsPercentIfAdded = pct(v), manaPerSecond = mana, mana = balance, notCalculated = C.unmappedStats(ge),
				replacesSameFamily = sameFamily,
				usedInOtherSkills = usedIn[ge.id],
			}
		elseif gemData.Tier and gemData.Tier > 0 then
			local off = C.offConditions(ge)
			if off then behindSetting[#behindSetting + 1] = { name = gemData.name, tier = gemData.Tier, settingOff = off, description = ge.description } end
		end
	end
end
dps()
table.sort(behindSetting, function(a, b) return a.name < b.name end)
table.sort(candidates, function(a, b) return a.dpsPercentIfAdded > b.dpsPercentIfAdded end)

-- PoB's data still contains supports that cannot be obtained in the live game (e.g. "Bleed I-IV").
-- They have no gem tier (Tier 0), but so do lineage supports, which drop as items. Tier-0 gems are
-- therefore kept apart, so they are never recommended without checking the game first.
local verified, unverified = {}, {}
for _, c in ipairs(candidates) do
	table.insert((c.tier and c.tier > 0) and verified or unverified, c)
end

-- 3. Best swaps: every current support against the 15 best verified candidates (the weakest support is
-- not always the one to replace: a strong support can still lose to a much stronger one)
local swaps = {}
for _, cur in ipairs(current) do
	for i = 1, math.min(15, #verified) do
		local c = verified[i]
		local v, mana, balance = tryWith(c.gemData, cur.gem)
		if v then
			swaps[#swaps + 1] = { remove = cur.name, add = c.name, dpsPercent = pct(v), tier = c.tier,
				manaPerSecond = mana, mana = balance, usageCondition = c.usageCondition,
				removedNotCalculated = cur.notCalculated }
		end
	end
end
dps()
table.sort(swaps, function(a, b) return a.dpsPercent > b.dpsPercent end)

-- 4. Best combination for extra sockets: supports without damage are taken out, then the free sockets
-- (extra ones plus the freed ones) are filled one by one with the candidate that adds the most on top
-- of those already chosen. Only the 15 best single candidates are tried after the first step.
local fill = nil
if extraSockets > 0 then
	local removed, chosen, steps = {}, {}, {}
	for _, cur in ipairs(current) do
		if math.abs(cur.dpsPercentIfRemoved) < 0.05 then
			cur.gem.enabled = false
			removed[#removed + 1] = cur.name
		end
	end
	local slots = extraSockets + #removed
	-- Supports with a usage condition are left out: PoB counts them as always active (upper bound only)
	local pool = {}
	for _, c in ipairs(verified) do
		if not c.usageCondition and #pool < 15 then pool[#pool + 1] = c end
	end
	local chosenFam = {}
	for _, cur in ipairs(current) do
		if cur.gem.enabled ~= false then
			for f in pairs(families(cur.gem.gemData.grantedEffect)) do chosenFam[f] = true end
		end
	end
	for step = 1, slots do
		local best, bestV, bestMana
		for _, c in ipairs(pool) do
			local clash = false
			for f in pairs(families(c.gemData.grantedEffect)) do if chosenFam[f] then clash = true end end
			if not c.taken and not clash then
				local v, mana = tryWith(c.gemData)
				if v and (not bestV or v > bestV) then best, bestV, bestMana = c, v, mana end
			end
		end
		if not best or bestV <= (steps[#steps] and steps[#steps].dps or base) * 1.001 then break end
		best.taken = true
		for f in pairs(families(best.gemData.grantedEffect)) do chosenFam[f] = true end
		local gem = newGem(best.gemData)
		table.insert(group.gemList, gem)
		chosen[#chosen + 1] = gem
		build.skillsTab:ProcessSocketGroup(group)
		steps[#steps + 1] = { add = best.name, tier = best.tier, dps = bestV, dpsPercentTotal = pct(bestV), manaPerSecond = bestMana,
			usageCondition = best.usageCondition }
	end
	-- Undo everything
	for _ = 1, #chosen do table.remove(group.gemList) end
	for _, cur in ipairs(current) do cur.gem.enabled = true end
	for _, c in ipairs(pool) do c.taken = nil end
	build.skillsTab:ProcessSocketGroup(group)
	for _, st in ipairs(steps) do st.dps = round(st.dps) end
	fill = { extraSockets = extraSockets, removed = removed, steps = steps,
		dpsPercentTotal = steps[#steps] and steps[#steps].dpsPercentTotal or 0 }
end

local function strip(list, n)
	local res = {}
	for i = 1, math.min(n, #list) do
		local e = {}
		for k, v in pairs(list[i]) do
			if k ~= "gem" and k ~= "gemData" then e[k] = v end
		end
		res[#res + 1] = e
	end
	return res
end

-- All trial changes must be undone; otherwise the numbers above are not trustworthy
local final = dps()
if math.abs(final - base) > 0.5 then
	C.emit({ error = string.format("Internal check failed: DPS after the trial swaps is %.1f instead of %.1f.", final, base) })
	return
end

C.emit({
	skill = skillName,
	dps = round(base),
	manaPerSecond = baseMana and round(baseMana) or nil,
	manaNow = baseBalance,
	maxTier = maxTier,
	bestCombination = fill,
	currentSupports = strip(current, #current),
	bestToAdd = strip(verified, top),
	behindSetting = behindSetting,
	bestSwaps = strip(swaps, top),
	unverifiedAvailability = strip(unverified, math.min(top, 4)),
	evaluatedCandidates = evaluated,
	config = C.configSettings(),
})
