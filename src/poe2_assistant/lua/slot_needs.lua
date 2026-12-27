-- What each equipped item carries: the build's resistances, attributes, life and damage with that slot empty.
-- So a replacement must bring at least the missing resistances and attributes (minimum values for a trade search).
-- Arguments: 1 = path to the build XML, 2 = slot (optional; all equipment slots by default)
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local SLOTS = { "Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt" }
local wanted = POBTOOL_ARGS[2]
if wanted and wanted ~= "" then
	if not build.itemsTab.slots[wanted] then
		C.emit({ error = "Unknown slot: " .. wanted .. ". Use one of: " .. table.concat(SLOTS, ", ") })
		return
	end
	SLOTS = { wanted }
end

local calc = build.calcsTab:GetMiscCalculator()
local mainIdx, mainName = C.mainDamageGroup(calc)
local function round(v) return math.floor((v or 0) * 10 + 0.5) / 10 end

local tradeHelpers = LoadModule("Classes/TradeHelpers")
local RES = { "Fire", "Cold", "Lightning", "Chaos" }
local function view(o)
	local v = { life = round(o.Life), energyShield = round(o.EnergyShield), ehp = round(o.TotalEHP),
		dps = round(C.dps(o)), spiritUnreserved = round(o.SpiritUnreserved),
		manaShortPerSecond = round((o.ManaPerSecondCost or 0) - (o.ManaRegenRecovery or 0)), resistances = {}, attributes = {} }
	for _, r in ipairs(RES) do
		v.resistances[r] = { value = round(o[r .. "Resist"]), overcap = round(o[r .. "ResistOverCap"]),
			missing = round(o["Missing" .. r .. "Resist"]) }
	end
	for _, a in ipairs({ "Str", "Dex", "Int" }) do
		v.attributes[a] = { value = round(o[a]), required = round(o["Req" .. a]),
			missing = math.max(0, round((o["Req" .. a] or 0) - (o[a] or 0))) }
	end
	return v
end

-- Leech this item is the only source of: the same item is put on once more without its leech lines. An empty slot
-- would not do, because without the weapon the main skill may not hit at all.
local LISTS = { enchantModLines = "enchant", runeModLines = "rune", implicitModLines = "implicit", explicitModLines = "explicit" }
local function leechOnlyHere(slotName, item, base)
	local copy, found = nil, false
	for listName in pairs(LISTS) do
		for _, ml in ipairs(item[listName] or {}) do found = found or ml.line:lower():find("leech", 1, true) end
	end
	if not found then return nil end
	copy = new("Item"):Item(item:BuildRaw())
	for listName in pairs(LISTS) do
		local list = copy[listName] or {}
		for i = #list, 1, -1 do
			if list[i].line:lower():find("leech", 1, true) then table.remove(list, i) end
		end
	end
	copy:BuildModList()
	local ok, o = pcall(calc, { repSlotName = slotName, repItem = copy, mainSocketGroup = mainIdx })
	if not ok or not o then return nil end
	local res = {}
	for key, stat in pairs({ life = "LifeLeechGainRate", mana = "ManaLeechGainRate" }) do
		if (base[stat] or 0) > 0 and round(o[stat]) == 0 then res[key] = round(base[stat]) end
	end
	return next(res) and res or nil
end

local base = calc({ mainSocketGroup = mainIdx })
local result = { mainSkill = mainName, now = view(base), slots = {} }
for _, slotName in ipairs(SLOTS) do
	local item = C.equipped(slotName)
	if item then
		-- repItem = nil: the slot is calculated empty
		local ok, o = pcall(calc, { repSlotName = slotName, mainSocketGroup = mainIdx })
		if ok and o then
			-- The item's own lines (for trade filters: what a replacement should keep) and its item class
			-- kind: implicit or explicit (what a replacement rolls), rune (socketed, comes with the sockets), enchant
			local lines = {}
			for listName, kind in pairs(LISTS) do
				for _, ml in ipairs(item[listName] or {}) do
					local text = ml.range and itemLib.applyRange(ml.line, ml.range, ml.valueScalar) or ml.line  -- the rolled value
					lines[#lines + 1] = { text = text, kind = kind }
				end
			end
			local baseNeeds, req = {}, item.base and item.base.req or {}
			for _, a in ipairs({ "str", "dex", "int" }) do
				if (req[a] or 0) > 0 then baseNeeds[#baseNeeds + 1] = a end
			end
			result.slots[#result.slots + 1] = { slot = slotName, item = C.itemSummary(item), itemClass = item.base and item.base.type,
				tradeCategory = tradeHelpers.getTradeCategory(slotName, item), baseNeeds = baseNeeds, lines = lines, without = view(o), leechOnlyHere = leechOnlyHere(slotName, item, base),
				attributeSwap = C.attributeSwap(calc, { repSlotName = slotName, mainSocketGroup = mainIdx }, o) }
		else
			result.slots[#result.slots + 1] = { slot = slotName, item = C.itemSummary(item), error = tostring(o) }
		end
	end
end
C.emit(result)
