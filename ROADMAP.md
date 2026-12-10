# Roadmap

What is planned for Zedstead, and what is not. There are no dates. The order inside a group is a rough priority, not a promise.

Each item has a fixed id (R1, R2 ...) that is the same in `ROADMAP.md` and `plans/ROADMAP.md`. An id never changes when the order changes. A new item takes the next free id.

A bug that breaks a server or loses data does not wait for this list: report it as an [issue](https://github.com/robba86/zedstead/issues).

## New features and improvements

1. R1 **Improve Scheduler, backups and Doctor notices**
2. R2 **Improve Presets and Types**
3. R3 **Presets as a tab in Configs - its own tabs become sub-tabs under Configs → Presets, with links, nav, search and help in the app and the zedstead-site docs and feature list moved along**
4. R4 **Improve Mods page**
5. R5 **Improve Map editor**
6. R6 **Flag edits that require a storage wipe:**
7. R7 **Allow item chances above 1 in cargo groups**
8. R8 **Add support for Badlands' new mission files**
9. R9 **Follow each DayZ patch - a notice on the Dashboard and in `zsm doctor` when Steam has a newer DayZ server build than the installed**
10. R10 **More pre-configured mods**
11. R11 **Improve Settings page**
12. R12 **Improve Players and bans**
13. R13 **Improve Analysis**
14. R14 **Improve Scheduler and Update**
15. R15 **A bundle import rebuilds the service unit**
16. R16 **Mission references checked before a boot**
17. R17 **Editors for documented files that are Raw-only today**
18. R18 **Settings in two files - warn on the Gameplay page and in doctor that its edits do nothing**
19. R19 **Kick codes in plain words**
20. R20 **Improve Log Analyzer engine-line detection and severity classification**
21. R21 **Stock mission merge keeps the order of repeated entries**
22. R22 **A Windows beginner, in the docs**
23. R23 **Docker Desktop on Windows, in the docs**
24. R24 **Two animation mods, before a start - Conflicts tab should warn**
25. R25 **Log Analyzer index in the background**
26. R26 **Update toasts without a Steam API key**
27. R27 **Improve Migrate players.db to another map**
28. R28 **FTP/SFTP mode for rented servers**
29. R29 **Additional languages - the app is English only today**
30. R30 **Windows unattended installer**
31. R31 **Add Player-Aware Scheduled Restarts with Execution Logging**
32. R32 **Improve Firewall**
33. R33 **Improve Doctor**
34. R34 **More Community maps**
35. R35 **Improve Expansion and TraderPlus editor details**
36. R36 **Improve Linux installer on a bare machine**
37. R37 **An AI assistant for the admin**
38. R38 **Live map**
39. R39 **Killfeed**
40. R40 **Search over live server data**
41. R41 **Row detail sections in the editors**
42. R42 **Update button on Windows**
43. R43 **Your own maps**
44. R44 **Live SteamCMD output on Windows**
45. R45 **Restore to default in every config form**
46. R46 **Map Editor - Loot layer value tiers**
47. R47 **Ask for a server's join password**
48. R49 **Improve Bans, whitelist and priority files**
49. R50 **Improve Logs and sessions**
50. R51 **Links to outside DayZ docs/wiki**
51. R52 **Loot spots inside a building**
52. R53 **Notices with the browser closed**
53. R54 **Restart a frozen server**
54. R55 **Timed RCon messages**
55. R56 **A ping limit over RCon**
56. R57 **Skip one scheduled restart**
57. R58 **Clone a server for testing**
58. R59 **Access per server**
59. R60 **Roll back a Zedstead update**
60. R61 **Log archive**
61. R62 **Loot recommendations**
62. R63 **A page for each player**
63. R64 **Improve Quick tweak - say what 1x means on a card**
64. R65 **Motorbikes on community maps - a quick tweak adds the 1.30 bikes to a mission that lacks them, with positions from its car spawns**
65. R66 **Download mods without installing them - `zsm mods download <id>...` (and a Launcher list file) fetches Workshop items into the workshop folder, leaving the mod list and server dir untouched**
66. R68 **Text config class names skip forward declarations - `_extract_class_names_text` counts `class MilitaryBelt;` as a class the mod defines, unlike the binary reader**
67. R69 **A hand-placed mod folder survives `zsm mods copy` - `zsm mods add @Name` without a Workshop ID makes a non-local entry, so `remove_server_mods` moves its folder into `.zsm-mod-rollback` and nothing copies it back; mark such a mod local or warn at add time**
68. R70 **Job logs show the Steam account name - SteamCMD's `Logging in user '<name>'` line reaches the activity drawer and every install or update log, so a viewer role sees it; mask it like the password**
69. R71 **Readable labels for the last snake_case texts - the Mission update conflict picker shows `mine`/`dayz`/`ask` and the Update merge card names `mission_update_conflict`; Backups names `backup_max_count` and `bundle_export_dir`; the Analysis Economy table shows rarity values such as `very_rare`**
70. R72 **Doctor reads a running DayZ server as a non-DayZ process - its port check names the process `enfMain`, and it does not say when the port belongs to another DayZ server on the same host (then A2S and RCon reach that server)**
71. R73 **Next restart and the Scheduled tasks tile disagree - the Dashboard tile counts down to an unscheduled task while the status bar shows "—"; right after Install timers a task due next minute shows "Next run 0m"**
72. R74 **Tasks added through the API leave timers uninstalled - the Scheduler then says "Timers are out of date (2 not installed)"; install them on add, or say why not**
73. R75 **Scheduler time zone text disagrees - the intro says "this machine's local time", the table says "the server's time (UTC)"**
74. R76 **Quick setup with no tested mod set - on a map where no mod set passed a boot test the mod step is empty with no word why**
75. R77 **Bulk multiplier keeps its value after Apply - a second Apply doubles again; reset the boxes to 1 after Apply**
76. R78 **Bulk and Fill versions look like single saves - Versions and Change history label them "Editor save"; name them "Bulk multiply" and "Fill"**
77. R79 **Fill toast counts filtered rows - "Filled 303 entries" counts the filter, not the rows that changed**
78. R80 **Config editor header details - the breadcrumb shows "Types.xml" in one editor and lowercase "globals" in another; the Raw and Versions tabs drop the About and docs buttons; a diff in Versions leaves a large empty gap above it; Change history reads "Version restored … before restore to v1"**
79. R81 **TraderPlus cards contradict their banner - the cards say "stored in Zedstead's config.json" while the banner says the files come from the TraderPlus mod**
80. R82 **Custom config counts a replaced file as Active - after a take over the summary still reads "1 Active · 1 Off"**
81. R83 **Status pills in Title Case - "Replaced By Your Copy" and "Merged Vs Yours" break the sentence case of the rest of the UI**
82. R84 **The read-only table of a mod file looks editable - its values sit in input-like boxes**
83. R85 **Service install refuses after a mod list restore - the restored list changes `-mod=`, so `zsm service install` reads the unit as edited by hand; `zsm -y service generate` fixes it, plain `generate` only prints a preview**
84. R86 **Server log analysis flags vanilla classes - AKM, AK101, M4A1 and others show as "types.xml entry has no such class ×22"**
85. R87 **A removed ban stays in `ban_metadata.json`**
86. R88 **The open panel misses `zsm settings set` - a change in config.json from the terminal is not picked up until the panel restarts**
87. R89 **Loot balance mod row after Undo - the row keeps "1 auto file" until a reload, and Undo last stays after the auto file is deleted**
88. R90 **Map editor layer links - the Base map Buildings switch also opens the Loot finder in Building mode; the Players tab does not turn on the Player Spawns layer (the reverse works) and hopper markers hide under traveller markers; `/map-editor?layers=spawns` opened fresh draws every event while every row shows unticked**
89. R91 **Map editor event detail - Back clears the filter text, and the "Save as manual XML file" button looks disabled**
90. R92 **Trader popup label overlap - "Id (stock/categories)" runs into its picker box**
91. R93 **Presets tab URL uses the label - `?tab=Quick+Tweaks` instead of a slug like other pages**
92. R94 **A Quick Tweak already at its level says "Applied … 0 file(s) changed" - say that nothing changed**
93. R95 **Weather presets on a stock mission do nothing until Enable Weather - stock cfgweather.xml has enable="0"; say so on the preset or offer to enable it on apply**

## Not planned

1. **Console servers (PS4/Xbox)**: the licence is exclusive to one host.
2. **Uptime guarantees, 24/7 support, hardware**: that is a hosting company's product.
3. **Telemetry that is on by default**: the server list and the install counter are opt-in.
4. **Its own DDoS protection**: that belongs with the VPS provider.
