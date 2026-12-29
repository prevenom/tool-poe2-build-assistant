-- What a modifier would add to the build: each line is added on its own as a Custom Modifier group,
-- the build is recalculated in full, and damage, EHP, life and the mana balance are compared.
-- Arguments: 1 = path to the build XML, 2 = file with one modifier line per line (empty: a standard set)
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local DEFAULT = {
	"+50 to maximum Life", "+50 to maximum Mana",
	"+10% to Fire Resistance", "+10% to Cold Resistance", "+10% to Lightning Resistance", "+10% to Chaos Resistance",
	"+30 to Strength", "+30 to Dexterity", "+30 to Intelligence",
	"Adds 10 to 20 Physical Damage to Attacks", "20% increased Critical Hit Chance", "+20% to Critical Damage Bonus",
	"10% increased Attack Speed", "+1 to Level of all Melee Skills", "30% increased Evasion Rating",
	"15% increased Mana Cost Efficiency", "20% increased Mana Regeneration Rate",
}
local lines = {}
local f = POBTOOL_ARGS[2] and io.open(POBTOOL_ARGS[2], "rb")
if f then
	for l in f:read("*a"):gmatch("[^\r\n]+") do
		l = l:gsub("^%s+", ""):gsub("%s+$", "")
		if l ~= "" then lines[#lines + 1] = l end
	end
	f:close()
end
local custom = #lines > 0
if not custom then lines = DEFAULT end

local calc = build.calcsTab:GetMiscCalculator()
local mainIdx, mainName = C.mainDamageGroup(calc)
local cfg = build.configTab
local set = cfg.configSets and cfg.configSets[cfg.activeConfigSetId]
local TITLE = "Stat value (assistant)"

local function round(v) return math.floor(v * 10 + 0.5) / 10 end
local function measure(line)
	for i = #set.customModsList, 1, -1 do
		if set.customModsList[i].title == TITLE then table.remove(set.customModsList, i) end
	end
	if line then table.insert(set.customModsList, { title = TITLE, enabled = true, text = line }) end
	cfg:BuildModList()
	build.mainSocketGroup = mainIdx
	build.buildFlag = true
	runCallback("OnFrame")
	local o = build.calcsTab.mainOutput
	return { dps = C.dps(o), ehp = o.TotalEHP or 0, life = o.Life or 0,
		-- While attacking: regeneration and leech minus the cost of the main skill
		mana = (o.ManaRegenRecovery or 0) + (o.ManaLeechGainRate or 0) - (o.ManaPerSecondCost or 0) }
end

if not set then
	C.emit({ error = "This build has no Configuration set." })
	return
end
local base = measure(nil)
local rows = {}
for _, line in ipairs(lines) do
	local m = measure(line)
	-- PoB parses the line like an item modifier; lines it does not understand change nothing
	local parsed = select(2, modLib.parseMod(line)) == nil
	rows[#rows + 1] = {
		line = line, understood = parsed,
		dpsPercent = base.dps > 0 and round((m.dps / base.dps - 1) * 100) or 0,
		ehpPercent = base.ehp > 0 and round((m.ehp / base.ehp - 1) * 100) or 0,
		life = round(m.life - base.life),
		manaBalanceChange = round(m.mana - base.mana),
	}
end
measure(nil)
C.emit({ mainSkill = mainName, standardSet = not custom, rows = rows,
	manaBalanceNow = round(base.mana) })
