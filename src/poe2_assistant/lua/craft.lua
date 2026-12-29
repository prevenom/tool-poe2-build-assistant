-- Item crafting with PoB's item data: base types, the modifiers a base can roll (with tiers),
-- and what a crafted item or each single modifier would change for the build.
-- Arguments: 1 = path to the build XML, 2 = mode ("bases", "mods", "evaluate"), 3 = file with JSON arguments
--   mods:     { base = "Cinquedea", ilvl = 82 }
--   evaluate: { base, ilvl, slot = "auto" | slot name, mods = { modId, ... }, roll = 0..1, rank = true|false }
-- Modifiers come from three sources: "natural" (normal rolls), "essence" and "desecrated".
-- Rolls inside a range are set by `roll` (1 = highest value, 0.5 = middle).
--   appraise: { text = item text (game or trade site), slot } -> which modifiers the item has (tier,
--             prefix or suffix), free slots, and what the best modifier for each free slot would add
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])
local mode = POBTOOL_ARGS[2]
local args = require("dkjson").decode(C.readFile(POBTOOL_ARGS[3])) or {}

-- Item classes that can be crafted with prefixes and suffixes and are worn in a gear slot
local GEAR = {
	["Helmet"] = true, ["Body Armour"] = true, ["Gloves"] = true, ["Boots"] = true, ["Belt"] = true,
	["Amulet"] = true, ["Ring"] = true, ["Shield"] = true, ["Focus"] = true, ["Quiver"] = true,
	["Buckler"] = true, ["Jewel"] = true,  -- jewels go into passive tree sockets
	["Wand"] = true, ["Staff"] = true, ["Sceptre"] = true,  -- caster weapons: PoB gives them no attack values
	["Flask"] = true, ["Charm"] = true,    -- magic only: one prefix and one suffix
}
local function craftable(base)
	if base.hidden then return false end
	return GEAR[base.type] or base.weapon ~= nil
end
-- Prefixes (and suffixes) an item can have: flasks and charms 1 (magic), jewels 2, everything else 3
local function isMagic(base) return base.type == "Flask" or base.type == "Charm" end
local function affixLimit(base)
	if isMagic(base) then return 1 end
	return base.type == "Jewel" and 2 or 3
end
local function header(name) return isMagic(data.itemBasesByName[name][1]) and ("Rarity: MAGIC\n" .. name) or ("Rarity: RARE\nCrafted Item\n" .. name) end

local function strip(s) return (tostring(s or ""):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")) end

if mode == "bases" then
	local list = {}
	for name, same in pairs(data.itemBasesByName) do
		local base = same[1]  -- several bases can share a name; PoB sorts the default first
		if craftable(base) then
			list[#list + 1] = {
				name = name, type = base.type, subType = base.subType,
				level = base.req and base.req.level or 1,
				implicit = base.implicit and strip(base.implicit) or nil,
				str = base.req and base.req.str or 0, dex = base.req and base.req.dex or 0, int = base.req and base.req.int or 0,
			}
		end
	end
	table.sort(list, function(a, b)
		if a.type ~= b.type then return a.type < b.type end
		if a.level ~= b.level then return a.level < b.level end
		return a.name < b.name
	end)
	C.emit({ bases = list })
	return
end

-- bases_compare: the same modifiers on every base of the item class in a slot, to pick the best base.
-- args: { slot, lines = { ... } (empty: the explicit modifiers of the worn item), quality = 20 }
if mode == "bases_compare" then
	local slot = tostring(args.slot or "")
	local worn = C.equipped(slot)
	if not worn then
		C.emit({ error = "No item is worn in " .. slot .. "." })
		return
	end
	local lines = {}
	for _, l in ipairs(args.lines or {}) do if tostring(l):match("%S") then lines[#lines + 1] = tostring(l) end end
	local fromWorn = #lines == 0
	if fromWorn then
		-- the rolled values of the worn item, not its ranges
		for _, ml in ipairs(worn.explicitModLines or {}) do
			lines[#lines + 1] = itemLib.applyRange(ml.line, ml.range or 0.5, ml.valueScalar)
		end
	end
	local quality = math.max(0, math.min(20, tonumber(args.quality) or 20))
	local calc = build.calcsTab:GetMiscCalculator()
	local mainIdx, mainName = C.mainDamageGroup(calc)
	local now = calc({ mainSocketGroup = mainIdx })
	local function dps(o) return C.dps(o) end
	local rows = {}
	for name, same in pairs(data.itemBasesByName) do
		local b = same[1]
		if not b.hidden and b.type == worn.base.type and (b.subType == worn.base.subType) then
			local t = { "Rarity: RARE", "Test", name, "Quality: " .. quality, "Item Level: 82" }
			local impl = {}
			for line in (b.implicit or ""):gmatch("[^\n]+") do impl[#impl + 1] = itemLib.applyRange(line, 1) end
			t[#t + 1] = "Implicits: " .. #impl
			for _, l in ipairs(impl) do t[#t + 1] = l end
			for _, l in ipairs(lines) do t[#t + 1] = l end
			local ok, item = pcall(function()
				local it = new("Item"):Item(table.concat(t, "\n"))
				it:NormaliseQuality(); it:BuildModList()
				return it
			end)
			if ok and item and item.base then
				local okc, o = pcall(calc, { repSlotName = slot, repItem = item, mainSocketGroup = mainIdx })
				if okc and o then
					rows[#rows + 1] = { base = name, level = b.req and b.req.level or 1, implicit = b.implicit and strip(b.implicit) or nil,
						dpsPercent = math.floor((dps(o) / math.max(dps(now), 1e-9) - 1) * 1000 + 0.5) / 10,
						ehpPercent = math.floor(((o.TotalEHP or 0) / math.max(now.TotalEHP or 1, 1e-9) - 1) * 1000 + 0.5) / 10,
						physicalDps = item.weaponData and item.weaponData[1] and item.weaponData[1].PhysicalDPS
							and math.floor(item.weaponData[1].PhysicalDPS * 10 + 0.5) / 10 or nil,
						worn = name == worn.baseName, usableNow = (b.req and b.req.level or 1) <= (build.characterLevel or 100) }
				end
			end
		end
	end
	table.sort(rows, function(a, b) return a.dpsPercent + a.ehpPercent > b.dpsPercent + b.ehpPercent end)
	C.emit({ slot = slot, mainSkill = mainName, wornBase = worn.baseName, quality = quality, lines = lines,
		linesFromWornItem = fromWorn, characterLevel = build.characterLevel, rows = rows,
		note = "Gains compared with the item worn now; the same modifiers on each base, with the base's highest implicit roll." })
	return
end

-- appraise: the pasted item decides base and item level
local given = nil
if mode == "appraise" then
	local raw = tostring(args.text or ""):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")
	given = new("Item"):Item(raw)
	if not given.base then
		C.emit({ error = "PoB could not read the item (unknown base type)." })
		return
	end
	given.rawText = raw
	args.base = given.baseName
	args.ilvl = given.itemLevel or 82
end

local baseName = tostring(args.base or "")
-- Without a base: the base of the item worn in the given slot
if baseName == "" and args.slot and args.slot ~= "auto" then
	local worn = C.equipped(args.slot)
	baseName = worn and worn.baseName or ""
	if baseName == "" then
		C.emit({ error = "No item is worn in " .. tostring(args.slot) .. "; name a base type." })
		return
	end
end
local base = data.itemBasesByName[baseName] and data.itemBasesByName[baseName][1]
if not base or not craftable(base) then
	C.emit({ error = "Unknown or not craftable base type: " .. baseName })
	return
end
local ilvl = math.max(1, math.min(100, tonumber(args.ilvl) or 82))

-- A blank item of this base, for PoB's own spawn weight check
local blank = new("Item"):Item(header(baseName))

-- All modifiers this base can get, as { id = { mod, source } }
local function modPool()
	local pool = {}
	for id, mod in pairs(blank.affixes or {}) do
		if (mod.type == "Prefix" or mod.type == "Suffix") and blank:GetModSpawnWeight(mod) > 0 then
			pool[id] = { mod = mod, source = "natural" }
		end
	end
	-- Desecrated modifiers as PoB's own crafting window picks them: by their tags, with the base's own weights
	local function isDesecrated(mod)
		for _, tag in ipairs(mod.modTags or {}) do
			if tag == "ulaman_mod" or tag == "amanamu_mod" or tag == "kurgal_mod" or tag == "unveiled_mod" then return true end
		end
	end
	for id, mod in pairs(data.itemMods.Desecrated or {}) do
		if (mod.type == "Prefix" or mod.type == "Suffix") and not pool[id] and isDesecrated(mod)
			and blank:GetModSpawnWeight(mod) > 0 then
			pool[id] = { mod = mod, source = "desecrated" }
		end
	end
	-- Essences name the modifier per item class (base.type, or base.subType for shields)
	for _, ess in pairs(data.essences or {}) do
		local id = ess.mods and (ess.mods[base.type] or (base.subType and ess.mods[base.subType .. base.type])
			or (base.subType and ess.mods[base.subType]))
		local mod = id and (data.itemMods.Item[id] or data.itemMods.Exclusive[id])
		if mod and (mod.type == "Prefix" or mod.type == "Suffix") then
			local e = pool[id]
			if not e then
				e = { mod = mod, source = "essence" }
				pool[id] = e
			end
			e.essences = e.essences or {}
			e.essences[#e.essences + 1] = { name = ess.name, level = ess.tierLevel or 0 }
		end
	end
	return pool
end
local pool = modPool()

local function lines(mod, roll)
	local out = {}
	for i, line in ipairs(mod) do
		out[i] = roll and itemLib.applyRange(line, roll) or line
	end
	return out
end

-- Groups of tiers: same group and type, tiers sorted from highest level (tier 1) down
local function groups()
	local byKey, list = {}, {}
	for id, e in pairs(pool) do
		local key = e.source .. "|" .. e.mod.type .. "|" .. (e.mod.group or id)
		local g = byKey[key]
		if not g then
			g = { key = key, type = e.mod.type, source = e.source, tiers = {} }
			byKey[key] = g
			list[#list + 1] = g
		end
		g.tiers[#g.tiers + 1] = { id = id, level = e.mod.level or 1, lines = lines(e.mod), affix = e.mod.affix,
			essences = e.essences, tags = e.mod.modTags }
	end
	for _, g in ipairs(list) do
		for _, t in ipairs(g.tiers) do
			if t.essences then
				table.sort(t.essences, function(a, b) return a.level < b.level end)
				local names = {}
				for i, e in ipairs(t.essences) do names[i] = e.name end
				t.essences = names
			end
		end
		table.sort(g.tiers, function(a, b) return a.level > b.level end)
		for i, t in ipairs(g.tiers) do t.tier = i end
		-- Best tier this item level can roll
		for _, t in ipairs(g.tiers) do
			if t.level <= ilvl then g.best = t.id break end
		end
		g.label = g.tiers[1].lines[1]
	end
	table.sort(list, function(a, b) return a.label < b.label end)
	return list
end

if mode == "mods" then
	C.emit({ base = baseName, type = base.type, ilvl = ilvl, implicit = base.implicit and strip(base.implicit) or nil,
		limit = affixLimit(base), socketLimit = base.socketLimit or 0, groups = groups() })
	return
end

-- ---------- evaluate: the crafted item against the equipped one, and each modifier's gain ----------
local roll = tonumber(args.roll) or 1
-- Sockets (up to the base's limit) and what is socketed in them: rune or soul core names, "None" = empty
local socketCount = math.max(0, math.min(base.socketLimit or 0, tonumber(args.sockets) or 0))
local runes = {}
for i = 1, socketCount do
	local r = args.runes and args.runes[i]
	runes[i] = (type(r) == "string" and data.itemMods.Runes[r]) and r or "None"
end
local chosen = {}
for _, id in ipairs(args.mods or {}) do
	if pool[id] then chosen[#chosen + 1] = id end
end

local function itemText(ids, runeList)
	runeList = runeList or runes
	local implicits = {}
	if base.implicit then
		for line in base.implicit:gmatch("[^\n]+") do implicits[#implicits + 1] = itemLib.applyRange(line, roll) end
	end
	local t = { header(baseName), "Item Level: " .. ilvl }
	if socketCount > 0 then
		t[#t + 1] = "Sockets: " .. string.rep("S ", socketCount):sub(1, -2)
		for i = 1, socketCount do t[#t + 1] = "Rune: " .. (runeList[i] or "None") end
	end
	t[#t + 1] = "Implicits: " .. #implicits
	for _, l in ipairs(implicits) do t[#t + 1] = l end
	for _, id in ipairs(ids) do
		for _, l in ipairs(lines(pool[id].mod, roll)) do t[#t + 1] = l end
	end
	return table.concat(t, "\n")
end
local function makeItem(ids, runeList)
	local item = new("Item"):Item(itemText(ids, runeList))
	item:NormaliseQuality()
	item:BuildModList()
	return item
end

local item = given or makeItem(chosen)
if given then
	item:NormaliseQuality()
	item:BuildModList()
end
local limit = affixLimit(base)

-- Jewels: the passive tree's sockets, allocated ones and unallocated ones up to 4 points away
-- (their path is allocated for the calculation). Named by the nearest notable.
local sockets, addNodes = nil, nil
if item.type == "Jewel" then
	local notables = {}
	for _, n in pairs(build.spec.nodes) do
		if (n.type == "Notable" or n.type == "Keystone") and not n.ascendancyName and n.x then notables[#notables + 1] = n end
	end
	local function near(node)
		local best, bd
		for _, n in ipairs(notables) do
			local d = (n.x - node.x) ^ 2 + (n.y - node.y) ^ 2
			if not bd or d < bd then best, bd = n, d end
		end
		return best and best.dn or nil
	end
	sockets = {}
	for id, node in pairs(build.spec.nodes) do
		local slotName = "Jewel " .. id
		if node.type == "Socket" and not node.ascendancyName and build.itemsTab.slots[slotName]
			and (node.alloc or (node.pathDist and node.pathDist <= 4)) then
			local worn = C.equipped(slotName)
			sockets[#sockets + 1] = { slot = slotName, near = near(node), points = node.alloc and 0 or node.pathDist,
				worn = worn and worn.name or nil, node = node }
		end
	end
	-- Free allocated sockets first, then allocated ones with a jewel, then the closest unallocated ones
	table.sort(sockets, function(a, b)
		local ra = a.points > 0 and 2 or (a.worn and 1 or 0)
		local rb = b.points > 0 and 2 or (b.worn and 1 or 0)
		if ra ~= rb then return ra < rb end
		if a.points ~= b.points then return a.points < b.points end
		return a.slot < b.slot
	end)
	if #sockets == 0 then
		C.emit({ error = "This passive tree has no jewel socket that is allocated or up to 4 points away." })
		return
	end
end

-- Charms: three slots to choose from; flasks: life flasks go into Flask 1, mana flasks into Flask 2
local choices = nil
if item.type == "Charm" then
	choices = {}
	for i = 1, 3 do
		local worn = C.equipped("Charm " .. i)
		choices[#choices + 1] = { slot = "Charm " .. i, worn = worn and worn.name or nil }
	end
end

local slots = {}
if choices then
	local pick = nil
	for _, ch in ipairs(choices) do
		if ch.slot == args.slot then pick = ch.slot end
	end
	if not pick then
		for _, ch in ipairs(choices) do
			if not ch.worn and not pick then pick = ch.slot end
		end
	end
	slots = { pick or "Charm 1" }
elseif item.type == "Flask" then
	slots = { item.base.subType == "Mana" and "Flask 2" or "Flask 1" }
elseif sockets then
	local pick = sockets[1]
	for _, so in ipairs(sockets) do
		if so.slot == args.slot then pick = so end
	end
	slots = { pick.slot }
	if pick.points > 0 then
		addNodes = {}
		for _, p in ipairs(pick.node.path) do addNodes[p] = true end
	end
	for _, so in ipairs(sockets) do so.node = nil end
elseif args.slot and args.slot ~= "auto" and build.itemsTab.slots[args.slot] then
	slots = { args.slot }
elseif item.type == "Ring" then slots = { "Ring 1", "Ring 2" }
elseif item.base.weapon and not item.base.tags.twohand then slots = { "Weapon 1", "Weapon 2" }
elseif item.type == "Shield" or item.type == "Quiver" or item.type == "Focus" or item.type == "Buckler" then slots = { "Weapon 2" }
else slots = { item:GetPrimarySlot() } end
local slot = slots[1]

-- PoB only counts a flask or charm whose slot is switched on: calculate with it in use
local forcedActive = false
if item.type == "Flask" or item.type == "Charm" then
	local sl = build.itemsTab.slots[slot]
	if sl and not sl.active then sl.active = true; forcedActive = true end
end

-- Values of the flask or charm itself (recovery, duration, charges, effect)
local function ownStats(it, s)
	local f, ch = it and it.flaskData, it and it.charmData
	if it and it.type == "Flask" and f then
		if f.lifeTotal then s.FlaskLife = math.floor(f.lifeTotal + 0.5) end
		if f.manaTotal then s.FlaskMana = math.floor(f.manaTotal + 0.5) end
		s.FlaskDuration = f.duration
		s.Charges = math.floor((f.chargesMax or 0) + 0.5)
		s.ChargesUsed = f.chargesUsed
		s.ItemEffect = f.effectInc
		s.InstantPercent = f.instantPerc
	elseif it and it.type == "Charm" and ch then
		s.CharmDuration = ch.duration
		s.Charges = math.floor((ch.chargesMax or 0) + 0.5)
		s.ChargesUsed = ch.chargesUsed
		s.ItemEffect = ch.effectInc
	end
	return s
end

local calc = build.calcsTab:GetMiscCalculator()
local mainIdx, mainName = C.mainDamageGroup(calc)
local function measure(it)
	local ok, o = pcall(calc, { repSlotName = slot, repItem = it, mainSocketGroup = mainIdx, addNodes = addNodes })
	if not ok then return nil end
	local s = C.stats(o)
	s.DPS = math.floor(C.dps(o) * 10 + 0.5) / 10
	return ownStats(it, s)
end
local now = calc({ mainSocketGroup = mainIdx })
local equippedStats = C.stats(now)
equippedStats.DPS = math.floor(C.dps(now) * 10 + 0.5) / 10
ownStats(C.equipped(slot), equippedStats)
local craftedStats = measure(item)

local unsupported = {}
for _, ml in ipairs(item.explicitModLines or {}) do
	if ml.extra then unsupported[#unsupported + 1] = ml.line end
end
local prefixes, suffixes = 0, 0
for _, id in ipairs(chosen) do
	if pool[id].mod.type == "Prefix" then prefixes = prefixes + 1 else suffixes = suffixes + 1 end
end

-- ---------- appraise: what the pasted item has, and what crafting could add ----------
if given then
	-- Turns a modifier text such as "(170-179)% increased Physical Damage" into a pattern with captures
	-- and the ranges of its numbers
	local function template(line)
		local ranges = {}
		local pat = line:gsub("%((%-?[%d%.]+)%-(%-?[%d%.]+)%)", function(a, b)
			ranges[#ranges + 1] = { tonumber(a), tonumber(b) }
			return "\1"
		end)
		pat = pat:gsub("([%^%$%(%)%%%.%[%]%*%+%-%?])", "%%%1"):gsub("\1", "(%%-?[%%d%%.]+)")
		return "^" .. pat .. "$", ranges
	end
	local function fits(line, modLine)
		local pat, ranges = template(modLine)
		if #ranges == 0 then return line:match(pat) ~= nil end
		local caps = { line:match(pat) }
		if #caps ~= #ranges then return false end
		for i, r in ipairs(ranges) do
			local v = tonumber(caps[i])
			local lo, hi = math.min(r[1], r[2]), math.max(r[1], r[2])
			if not v or v < lo - 1e-6 or v > hi + 1e-6 then return false end
		end
		return true
	end
	-- Tier numbers per group (1 = highest), as in groups()
	local tierOf, tiersIn, bestAt = {}, {}, {}
	for _, g in ipairs(groups()) do
		for _, t in ipairs(g.tiers) do tierOf[t.id] = t.tier end
		for _, t in ipairs(g.tiers) do tiersIn[t.id] = #g.tiers end
		if g.best then for _, t in ipairs(g.tiers) do bestAt[t.id] = pool[g.best] and (function()
			for _, x in ipairs(g.tiers) do if x.id == g.best then return x.tier end end end)() end end
	end

	local lines = {}
	for _, ml in ipairs(item.explicitModLines or {}) do lines[#lines + 1] = { text = ml.line, used = false } end
	local found, usedGroups = {}, {}
	-- Modifiers with several lines first (hybrids), then single lines
	local ids = {}
	for id in pairs(pool) do ids[#ids + 1] = id end
	table.sort(ids, function(a, b)
		local na, nb = #pool[a].mod, #pool[b].mod
		if na ~= nb then return na > nb end
		return (pool[a].mod.level or 0) > (pool[b].mod.level or 0)
	end)
	for _, id in ipairs(ids) do
		local mod = pool[id].mod
		local g = mod.group or id
		if not usedGroups[pool[id].source .. g] then
			local hit, taken = {}, {}
			for _, ml in ipairs(mod) do
				for li, l in ipairs(lines) do
					if not l.used and not taken[li] and fits(l.text, ml) then taken[li] = true; hit[#hit + 1] = li; break end
				end
			end
			if #hit == #mod then
				for _, li in ipairs(hit) do lines[li].used = true end
				usedGroups[pool[id].source .. g] = true
				local textLines = {}
				for _, li in ipairs(hit) do textLines[#textLines + 1] = lines[li].text end
				found[#found + 1] = { id = id, group = g, type = mod.type, source = pool[id].source, lines = textLines,
					tier = tierOf[id], tiers = tiersIn[id], bestTier = bestAt[id], level = mod.level }
			end
		end
	end
	-- Lines left over: the base's implicit (trade site texts have no separate implicit section) or unknown
	local unknown, implicit = {}, {}
	for _, l in ipairs(lines) do
		if not l.used then
			local isImplicit = false
			for line in (base.implicit or ""):gmatch("[^\n]+") do
				if fits(l.text, strip(line)) then isImplicit = true end
			end
			if isImplicit then implicit[#implicit + 1] = l.text else unknown[#unknown + 1] = l.text end
		end
	end
	local pre, suf = 0, 0
	for _, f in ipairs(found) do if f.type == "Prefix" then pre = pre + 1 else suf = suf + 1 end end

	local rarity = item.rarity
	local craftable = (rarity == "RARE" or rarity == "MAGIC") and not item.corrupted and not item.sanctified and not item.mirrored
	local out = {
		appraise = true, base = baseName, ilvl = ilvl, slot = slot, rarity = rarity, mainSkill = mainName,
		corrupted = item.corrupted and true or false, sanctified = item.sanctified and true or false,
		modifiers = found, unknownLines = unknown, implicitLines = implicit, prefixes = pre, suffixes = suf, limit = limit,
		openPrefixes = math.max(0, limit - pre), openSuffixes = math.max(0, limit - suf), craftable = craftable,
	}
	-- Best modifier for each free slot: added with a middle roll to the item as it is, in the given slot
	if craftable and craftedStats and (out.openPrefixes > 0 or out.openSuffixes > 0) then
		local ranking = {}
		for _, g in ipairs(groups()) do
			local e = g.best and pool[g.best]
			local free = (g.type == "Prefix" and out.openPrefixes > 0) or (g.type == "Suffix" and out.openSuffixes > 0)
			if e and free and g.source ~= "desecrated" and not usedGroups[e.source .. (e.mod.group or g.best)] then
				local add = table.concat(lines and (function()
					local l = {}
					for i, x in ipairs(e.mod) do l[i] = itemLib.applyRange(x, 0.5) end
					return l end)() or {}, "\n")
				local ok, it = pcall(function()
					local x = new("Item"):Item(given.rawText .. "\n" .. add)
					x:NormaliseQuality(); x:BuildModList()
					return x
				end)
				local st = ok and measure(it)
				if st then
					local x = g.tiers[1]
					for _, tt in ipairs(g.tiers) do if tt.id == g.best then x = tt end end
					ranking[#ranking + 1] = { type = g.type, lines = x.lines, tier = x.tier, level = x.level, essences = x.essences,
						dpsPercent = craftedStats.DPS > 0 and math.floor((st.DPS / craftedStats.DPS - 1) * 1000 + 0.5) / 10 or 0,
						ehpPercent = (craftedStats.TotalEHP or 0) > 0 and math.floor((st.TotalEHP / craftedStats.TotalEHP - 1) * 1000 + 0.5) / 10 or 0 }
				end
			end
		end
		table.sort(ranking, function(a, b) return (a.dpsPercent + a.ehpPercent) > (b.dpsPercent + b.ehpPercent) end)
		out.craftOptions = ranking
	end
	C.emit(out)
	return
end

local result = {
	base = baseName, ilvl = ilvl, slot = slot, slots = slots, roll = roll, limit = limit, sockets = sockets,
	choices = choices, forcedActive = forcedActive, itemType = item.type,
	pathPoints = addNodes and (function() local n = 0 for _ in pairs(addNodes) do n = n + 1 end return n end)() or 0,
	mainSkill = mainName,
	text = itemText(chosen),
	replaces = C.itemSummary(C.equipped(slot)) or "(empty)",
	requirements = item.requirements and { level = item.requirements.level, str = item.requirements.str,
		dex = item.requirements.dex, int = item.requirements.int } or nil,
	equipped = equippedStats, crafted = craftedStats,
	unsupportedLines = unsupported,
	prefixes = prefixes, suffixes = suffixes,
}

-- Gain of adding the best tier of each group that still fits (max. 3 prefixes and 3 suffixes,
-- one modifier per group), measured against the crafted item so far
if args.rank and craftedStats then
	local usedGroup = {}
	for _, id in ipairs(chosen) do usedGroup[pool[id].mod.group or id] = true end
	local ranking = {}
	for _, g in ipairs(groups()) do
		local free = (g.type == "Prefix" and prefixes < limit) or (g.type == "Suffix" and suffixes < limit)
		local gid = g.best and (pool[g.best].mod.group or g.best)
		if g.best and free and not usedGroup[gid] then
			local ids = {}
			for i, id in ipairs(chosen) do ids[i] = id end
			ids[#ids + 1] = g.best
			local s = measure(makeItem(ids))
			if s then
				local d = {}
				for k, v in pairs(s) do
					local b = craftedStats[k]
					if type(v) == "number" and type(b) == "number" and math.abs(v - b) >= 0.05 then
						d[k] = math.floor((v - b) * 10 + 0.5) / 10
					end
				end
				ranking[#ranking + 1] = { key = g.key, id = g.best, delta = d,
					dpsPercent = craftedStats.DPS > 0 and math.floor((s.DPS / craftedStats.DPS - 1) * 1000 + 0.5) / 10 or 0,
					ehpPercent = (craftedStats.TotalEHP or 0) > 0 and math.floor((s.TotalEHP / craftedStats.TotalEHP - 1) * 1000 + 0.5) / 10 or 0 }
			end
		end
	end
	result.ranking = ranking
end
-- Runes and soul cores that fit this item (PoB's own list), and what each one adds in one socket:
-- the first empty socket, or the last one if all are filled
if socketCount > 0 and craftedStats then
	local options = {}
	for _, r in ipairs(build.itemsTab:GetValidRunesForItem(item)) do
		if r.name ~= "None" and not r.isSocketBound then
			options[#options + 1] = { name = r.name, type = r.type, level = r.req, lines = r.lines, limit = r.limit }
		end
	end
	table.sort(options, function(a, b) return a.name < b.name end)
	result.runeOptions = options
	result.runes = runes
	result.sockets = socketCount
	if args.rank then
		local target = socketCount
		for i = 1, socketCount do
			if runes[i] == "None" then target = i break end
		end
		local runeRanking = {}
		for _, o in ipairs(options) do
			local list = {}
			for i = 1, socketCount do list[i] = runes[i] end
			list[target] = o.name
			local st = measure(makeItem(chosen, list))
			if st then
				local d = {}
				for k, v in pairs(st) do
					local b = craftedStats[k]
					if type(v) == "number" and type(b) == "number" and math.abs(v - b) >= 0.05 then
						d[k] = math.floor((v - b) * 10 + 0.5) / 10
					end
				end
				runeRanking[#runeRanking + 1] = { name = o.name, delta = d,
					dpsPercent = craftedStats.DPS > 0 and math.floor((st.DPS / craftedStats.DPS - 1) * 1000 + 0.5) / 10 or 0,
					ehpPercent = (craftedStats.TotalEHP or 0) > 0 and math.floor((st.TotalEHP / craftedStats.TotalEHP - 1) * 1000 + 0.5) / 10 or 0 }
			end
		end
		result.runeRanking = runeRanking
		result.runeTarget = target
	end
end
C.emit(result)
