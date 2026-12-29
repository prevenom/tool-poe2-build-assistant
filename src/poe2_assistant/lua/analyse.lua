-- What a build consists of and what each part does in PoB: skills with supports, every item line and every
-- allocated passive with its text, whether PoB understands it, and what changes when it is taken away.
-- analysis.py works out from this what the build lives on.
-- Arguments: 1 = path to the build XML, 2 = file with an item to put on first, 3 = its slot,
-- 4 and 5 = passives to take out and to add, names separated by "|" (all optional)
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])
C.wear(POBTOOL_ARGS[2], POBTOOL_ARGS[3])
local changedPassives, problem = C.respec(POBTOOL_ARGS[4], POBTOOL_ARGS[5])
if problem then C.emit({ error = problem }) return end

local calc = build.calcsTab:GetMiscCalculator()
local function round(v) return math.floor((v or 0) * 10 + 0.5) / 10 end

-- Skills that deal damage, the main one first
local mainIdx, mainName = C.mainDamageGroup(calc)
local damage, groups = {}, C.skillGroups()
for _, g in ipairs(groups) do
	local ok, o = pcall(calc, { mainSocketGroup = g.index })
	if ok and o and C.dps(o) > 0 then
		table.insert(damage, g.index == mainIdx and 1 or #damage + 1, { index = g.index, name = g.name, base = o })
	end
end
if #damage == 0 then damage[1] = { index = mainIdx, name = mainName, base = calc({ mainSocketGroup = mainIdx }) } end
local base = damage[1].base

local WATCH = { "Life", "EnergyShield", "Mana", "Spirit", "TotalEHP", "EvadeChance", "FireResist", "ColdResist", "LightningResist",
	"ChaosResist", "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "Str", "Dex", "Int",
	"LifeRegenRecovery", "ManaRegenRecovery", "LifeLeechGainRate", "ManaLeechGainRate", "ManaPerSecondCost",
	"PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken" }

-- What is lost without this part: in % for damage and EHP, otherwise the plain difference
local function loss(extra)
	local r = {}
	local function percent(a, b) return a > 0 and round((1 - b / a) * 100) or 0 end
	for i, d in ipairs(damage) do
		local opts = { mainSocketGroup = d.index }
		for k, v in pairs(extra) do opts[k] = v end
		local ok, o = pcall(calc, opts)
		if not ok or not o then return nil end
		if i == 1 then
			r.dps, r.ehp, r.stats = percent(C.dps(d.base), C.dps(o)), percent(d.base.TotalEHP or 0, o.TotalEHP or 0), {}
			for _, k in ipairs(WATCH) do
				local diff = round((d.base[k] or 0) - (o[k] or 0))
				if diff ~= 0 then r.stats[k] = diff end
			end
			local move = round(((d.base.EffectiveMovementSpeedMod or 1) - (o.EffectiveMovementSpeedMod or 1)) * 100)
			if move ~= 0 then r.stats.MovementSpeed = move end
			-- Anything else PoB calculates (stun threshold, area of effect, ...)
			for k, v in pairs(d.base) do
				if type(v) == "number" and type(o[k]) == "number" and math.abs(v - o[k]) > math.abs(v) * 1e-6 + 1e-9 then
					r.anything = true
					break
				end
			end
			if r.dps ~= 0 then return r end
		else
			-- No damage for the main skill: does it help another skill?
			local p = percent(C.dps(d.base), C.dps(o))
			if p ~= 0 then
				r.otherSkill, r.otherDps = d.name, p
				return r
			end
		end
	end
	return r
end

local LISTS = { { "enchantModLines", "enchant" }, { "runeModLines", "rune" }, { "implicitModLines", "implicit" }, { "explicitModLines", "explicit" } }
local function rolled(ml) return ml.range and itemLib.applyRange(ml.line, ml.range, ml.valueScalar) or ml.line end

local items = {}
for _, slot in ipairs(build.itemsTab.orderedSlots) do
	local item = C.equipped(slot.slotName)
	if item then
		local s = C.itemSummary(item)
		local w = item.weaponData and item.weaponData[1]
		local entry = { slot = slot.slotName, name = item.title or item.name, base = item.baseName, type = item.type, rarity = item.rarity,
			physicalDps = s.physicalDps, totalDps = s.totalDps, attackRate = w and w.AttackRate, lines = {} }
		local jewel, extra = slot.nodeId ~= nil, item.type == "Flask" or item.type == "Charm"
		for _, list in ipairs(LISTS) do
			for i, ml in ipairs(item[list[1]] or {}) do
				local line = { text = rolled(ml), kind = list[2], pob = (ml.extra and "part") or (ml.modList and #ml.modList > 0 and "yes") or "no" }
				-- Flasks and charms only work while used; jewels are measured the same way as the rest
				if line.pob == "yes" and not extra then
					local ok, copy = pcall(function()
						local c = new("Item"):Item(item:BuildRaw())
						assert(c[list[1]][i] and c[list[1]][i].line == ml.line)
						table.remove(c[list[1]], i)
						c:BuildModList()
						return c
					end)
					if ok then line.without = loss({ repSlotName = slot.slotName, repItem = copy }) end
				end
				entry.lines[#entry.lines + 1] = line
			end
		end
		entry.jewel = jewel or nil
		items[#items + 1] = entry
	end
end

local passives, nodes, granted = {}, {}, {}
for id, node in pairs(build.spec.allocNodes) do nodes[id] = node end
for _, node in ipairs(C.grantedNodes()) do nodes[node.id], granted[node.id] = node, true end
for id, node in pairs(nodes) do
	if node.dn and node.sd and #node.sd > 0 and not C.isQuestNode(node) and node.type ~= "ClassStart" and node.type ~= "AscendClassStart"
		and node.type ~= "Socket" then
		local lines, understood = {}, false
		for i, text in ipairs(node.sd) do
			local m = node.mods and node.mods[i]
			lines[i] = { text = text, pob = m and m.list and (m.extra and "part" or "yes") or "no" }
			understood = understood or lines[i].pob == "yes"
		end
		passives[#passives + 1] = { id = id, name = node.dn, type = node.type, ascendancy = node.ascendancyName, attribute = node.isAttribute or nil,
			granted = granted[id],  -- by an item, e.g. the amulet's anoint
			lines = lines, without = understood and loss({ removeNodes = { [node] = true } }) or nil }
	end
end
table.sort(passives, function(a, b) return a.id < b.id end)

local weapons = {}
for _, slotName in ipairs({ "Weapon 1", "Weapon 2" }) do
	local item = C.equipped(slotName)
	local w = item and item.weaponData and item.weaponData[1]
	if w then
		local d = { slot = slotName, base = item.baseName, type = item.type, attackRate = w.AttackRate, critChance = w.CritChance, average = {} }
		for _, t in ipairs({ "Physical", "Fire", "Cold", "Lightning", "Chaos" }) do
			local avg = ((w[t .. "Min"] or 0) + (w[t .. "Max"] or 0)) / 2
			if avg > 0 then d.average[t] = round(avg) end
		end
		weapons[#weapons + 1] = d
	end
end

local dps = {}
for _, d in ipairs(damage) do
	dps[#dps + 1] = { skill = d.name, dps = round(C.dps(d.base)), speed = round(d.base.Speed), crit = round(d.base.CritChance),
		poison = round(d.base.PoisonChance), bleed = round(d.base.BleedChance), manaPerSecond = round(d.base.ManaPerSecondCost) }
end
C.emit({ class = build.spec.curClassName, ascendancy = build.spec.curAscendClassName, level = build.characterLevel,
	stats = C.stats(base), skills = groups, damage = dps, items = items, passives = passives, weapons = weapons, config = C.configSettings() })
