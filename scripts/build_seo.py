"""
Generate search-engine pages from the product data in gallery/index.html.

Creates (all regenerated every run, so they always match the gallery):
  factions/index.html            hub page: every faction, grouped by category
  factions/<slug>/index.html     one page per collection, real HTML Google can read
  products/<slug>/index.html     one page per eligible listing
  sitemap.xml, robots.txt

Run after build_gallery.py.  Usage: python scripts/build_seo.py
SITE_URL env var sets the public address (default https://www.kyoushuneko.com).
The sitemap also lists the hand-written main-site pages in STATIC_PAGES.
"""
import csv
import html
import json
from site_header import HEADER_CSS, header_html  # one shared header
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from collections import Counter, defaultdict
from pathlib import Path

from build_blog import get_blog_sitemap_routes
from build_gallery import catalog_categories, CATEGORY_MAP as GALLERY_CATEGORY_MAP
from build_products import (
    UNIT_TYPE_ORDER,
    build_product_pages,
    classify_unit_type,
    clean_collection_label,
)
from product_catalog import (
    DISPLAY_NAME,
    SEO_EXCLUDE,
    is_restricted_text,
    load_page_dates,
    load_seo_overrides,
    normalize_release_bundle,
    page_file_for_route,
    page_html_hash,
    product_collections,
    product_path,
    public_name,
    resolve_page_lastmod,
    save_page_dates,
)

SITE_URL = os.environ.get("SITE_URL", "https://www.kyoushuneko.com").rstrip("/")
ROOT = Path(__file__).resolve().parent.parent
MAIN_SITE = SITE_URL
PATREON = "https://www.patreon.com/Kyoushuneko_Miniatures"
MMF_PROFILE = "https://www.myminifactory.com/users/kyoushuneko"
MMF_TRIBES = "https://www.myminifactory.com/profile/kyoushuneko/tribe"

# Hand-written main-site pages (paths), added to the sitemap every run.
STATIC_PAGES = ["/merchants/", "/join/", "/where-to-buy/", "/faq/", "/welcome/", "/commissions/", "/as-seen-on/", "/about/", "/privacy-policy/", "/cookie-policy/", "/legal-notice/"]

# Category order on the hub page: Weird War first (core), Fantasy second (2027 focus), then the rest.
CATEGORY_ORDER = ["WW2", "Fantasy", "Sci-Fi", "Historical", "Modern Warfare", "Bundles", "Other"]

MIN_ITEMS = 3          # smaller collections are too thin for their own page

# Preserve existing live URL slugs for fantasy factions whose public display names were cleaned via DISPLAY_NAME.
PRESERVED_SLUGS = {
    "Amazon Fantasy": "amazon-9th-age-wp",
    "Araby": "araby-9th-age-wp",
    "Chinese Cathay": "chinese-cathay-9th-age-wp",
    "Fantasy Dwarf": "dwarf-army-9th-age-wp",
    "Gaelic Wood Elf": "gaelic-wood-elf-army-9th-age-wp",
    "High Elf": "high-elves-army-9th-age-wp",
    "Japanese Samurai": "japanese-samurai-army-9th-age-wp",
    "Krishnev": "krishnev-army-9th-age-wp",
    "Vampire": "vampire-army-9th-age-wp",
}

# Models that also belong on another faction page. MMF keeps each model in one
# collection, but players browse by army, so e.g. the Alien Invader models
# (MMF collection "Scifi") also show on the German Army page.
CROSS_LIST = [
    (re.compile(r"German Weird War", re.I), "WW2 German Army"),
    (re.compile(r"Chinese\s+Mutant Synths NRA", re.I), "WW2 Chinese NRA / Nationalists"),
]

# Short one-line summaries used in search meta descriptions (<= 300 chars).
# IP rules: no banned franchise names, no stat lines, compatibility wording only.
FACTION_COPY = {
    "WW2 Australia": "Australian infantry squads, Bush Walker recon walkers, PIAT and medic teams, and heroes including General Thomas Blamey and Sgt. Kelly.",
    "WW2 Chinese NRA / Nationalists": "Nationalist riflemen, SMG and LMG teams, cavalry with dadao swords, pack mules, an M116 howitzer and light tanks.",
    "WW2 Finland": "Finnish riflemen, sniper and mortar teams, Weird War ice shock troopers, Frost Seers, Ice Trolls and the Sisu Ice Golem, plus the White Death hero.",
    "WW2 German Army": "Night Stalkers, Vampiric Werebat Mutants, Rift Blood Commandos, Luftwaffe officers and auxiliaries, and a Luftwaffe flying saucer.",
    "WW2 Great Britain": "British rifle, LMG and MMG teams, Heavy Tesla Rifle teams, a Corgi dog handler team, and Automaton walkers in skirmisher, artillery, anti-tank and anti-aircraft builds.",
    "WW2 Imperial Japan": "Imperial Japanese riflemen, SMG and HMG teams, Assault Shadow Ninja, naval escorts, armored infantry, the Type 9 Ika naval walker and Admiral Yamamoto.",
    "WW2 India": "Indian infantry with sniper, mortar, PIAT, anti-tank and HMG teams, a flamethrower, forward scouts and an Indian Pattern Carrier.",
    "WW2 Papuan New Guinea": "Papuan Infantry riflemen and NCOs for Pacific theatre forces.",
    "WW2 Soviet": "Siberian Phantoms, Maidens of War infantry and commissars, Krepost Class Super Heavy Walker, Armored Assault Bears, flamethrower teams and NCOs.",
    "WW2 USA": "USMC riflemen, Jetpack Troopers, BAR, bazooka, flamethrower and combat shotgun teams, a Heavy Assault Walker, a Jeep and an M3 105mm howitzer.",
    "Dungeons and Dragons": "32mm fantasy tabletop RPG adventurers and characters including dwarf magicians, desert rangers, gunslingers, explorers, fisherfolk and a musketeer, compatible with Dungeons and Dragons and similar RPGs.",
}

# 100-140 word faction introductions grounded strictly in each range's real catalog.
# Two short paragraphs per faction for readability, AEO, and GEO.
FACTION_INTROS = {
    "Amazon Fantasy": (
        "The Amazon Fantasy range brings 32mm resin-printable jungle warriors, fast cavalry, and mystical leaders to fantasy tabletop wargaming. "
        "Core infantry units include Amazon Warriors armed with spears, macana clubs, and atlatl javelins alongside full command groups, "
        "backed by Terradon and Culchan riders for flanking speed.",
        "For centerpiece models and heavy support, the collection adds the Amazon Guardian Golem plus character heroes such as Lwaxana the Cursed Witch and Lyssie the Mounted Avenger. "
        "Every model is delivered as a print-ready digital STL for home resin 3D printing, and players without a printer can order physical resin casts through Kyoushuneko's directory of licensed Merchants."
    ),
    "Araby": (
        "The Araby collection offers a full 32mm fantasy desert army sculpted for rank-and-file mass battles and skirmish tabletop wargames. "
        "Field disciplined Palace Guard with great axes and command groups, stealthy Araby Assassins, and Mamaluke Cavalry mounted on unarmored, medium, and heavy armored horses with curved scimitars.",
        "Commanders and magical units anchor the force across the tabletop, including the Araby Great Sultan on foot and seated with Djinn Throne Bearers, the Golden Magus, Master Assassin Malik, and elemental Water, Fire, Wind, and Earth Djinn. "
        "All miniatures are supplied as digital STL files ready for home resin 3D printing, with physical prints available worldwide from licensed Merchants."
    ),
    "Chinese Cathay": (
        "Kyoushuneko's Chinese Cathay range provides a 32mm fantasy army inspired by imperial dynasties and mythical guardians, suited for rank-and-file tabletop wargames. "
        "Build core battle lines with Peasant Militia armed with crossbows, bows, swords, shields, and farm tools, supported by Terracotta Warriors in archer, crossbow, polearm, and sword-and-shield formations.",
        "Elite troops and heroes round out the roster with Jade Cavalry crossbow units, the Celestial Arcane General both on foot and mounted, and the Serpent Dragon Fei Lian as a dramatic centerpiece. "
        "Each unit downloads as a print-ready STL file for resin 3D printers, or can be ordered as physical prints through licensed Merchants."
    ),
    "Cyberpunk Dwarves (Grimdark)": (
        "The Cyberpunk Dwarves (Grimdark) collection outfits stout subterranean miners and expedition crews for grimdark sci-fi tabletop wargames and skirmish campaigns. "
        "The range centers on Dwarf Miner Expedition squads led by an Expedition Captain, backed by Drillers, Crushers, Sentries, Scouts, and Colonial Space Dwarf infantry units.",
        "Mechanized support gives the force heavy punch and battlefield mobility on the table, featuring the Dwarf Termite Assault Pod, Pathfinder Truck, Armored Dwarf Miner Truck, Dwarf Mech walkers, and Colonial Space Dwarf Spaceship. "
        "Every kit is supplied as a digital STL file engineered for clean resin 3D printing at home, with physical resin prints offered by Kyoushuneko's licensed Merchants."
    ),
    "Cyberpunk Green Skins (Grimdark)": (
        "Cyberpunk Green Skins (Grimdark) brings scrappy, ramshackle goblin crews and improvised war machines to grimdark sci-fi skirmish and mass-battle army games. "
        "Infantry options include Space Goblin Herds armed with pistols, Goblin Guards, Oilers, Riggers, and Gun Masters, led onto the field by the Red Goblin Leader and Goblin Commander.",
        "For mechanical firepower and chaotic support, the faction fields three distinct Goblin Walker variants, a Space Goblin Scrap Tank with crew, a Goblin Tank, and even a Goblin Biplane for reckless air cover. "
        "All models are available as print-ready STL downloads on MyMiniFactory, and tabletop gamers without a 3D printer can purchase physical prints from licensed Merchants."
    ),
    "Dungeons and Dragons": (
        "This 32mm fantasy tabletop RPG collection features characterful adventurers, heroes, and village NPCs compatible with Dungeons and Dragons and similar fantasy roleplaying games. "
        "Build memorable player characters or campaign encounters with named dwarf sculpts including Dwarf Magician Brundir Spellforge, Dwarf Desert Ranger Borik Desertwalker, Thordrom Gunslinger, and Balgram the Explorer.",
        "Rounding out the party and town roster are the dashing Valentine Muskateer and three distinct Dwarf Fisherfolk sculpts ideal for docks, taverns, or roadside quests. "
        "Every miniature is supplied as a print-ready digital STL file for home resin 3D printing, and players without a 3D printer can order physical resin prints from Kyoushuneko's licensed Merchants."
    ),
    "Fantasy Dwarf": (
        "The Fantasy Dwarf collection delivers a classic 32mm fantasy hold of heavily armored infantry, black-powder gunlines, and rune-forged constructs for mass-battle and skirmish tabletop wargaming. "
        "Build steadfast regiments with Hammermen, Heavy Melee Units, Musketmen, Crossbowmen, Steam Armor troops, and dedicated Command Groups.",
        "Artillery, heroes, war machines, and constructs add tactical variety across the tabletop, including Dwarf Cannoneer Units, Steam Tanks, the Dwarf Steam Gyrocopter, multiple Rune Guardian Golem poses, a Dwarf Engineer Hero, a Brew Master, and a Feudal Fantasy Female Dwarf Samurai modular kit. "
        "Every model arrives as a resin-ready digital STL, with physical resin prints available worldwide through Kyoushuneko's licensed Merchants."
    ),
    "Fantasy Bundle Set Collection": (
        "The Fantasy Bundle Set Collection gathers Kyoushuneko Miniatures' complete monthly 32mm Fantasy STL releases into convenient all-in-one army drops for home printing. "
        "Each bundle combines the month's infantry regiments, command groups, heroes, cavalry, war machines, or modular head packs into a single download at bundle value compared with individual listings.",
        "Releases span Japanese Samurai and Ashigaru waves, Chinese Cathay, Araby, Fantasy Dwarves, Ordo Luminis, Spanish Maid at Arms, Gaelic Wood Elves, High Elves, and more. "
        "Every bundle is supplied as digital STL files prepared for home resin 3D printing, while players looking for finished resin models can contact Kyoushuneko's licensed Merchants."
    ),
    "FREE STL": (
        "Kyoushuneko's Free STL samples let you test our sculpting detail, part fit, and resin printing workflow before committing to a full faction or monthly bundle. "
        "The free range spans multiple studio lines, including a Feudal Japanese Hallway Retainer, the Shoshin: The Path of Ascension campaign sample, Hell Bat C, and Japanese Weird War head upgrade packs for Armored Infantry and Assault Shadow Ninja.",
        "Download any free STL directly from MyMiniFactory to run a test print on your home resin printer and check how our 28mm and 32mm proportions match your tabletop collection. "
        "If you prefer physical miniatures instead of printing at home, browse our directory of licensed Merchants."
    ),
    "Gaelic Wood Elf": (
        "The Gaelic Wood Elf range brings Celtic-inspired woodland guardians and living forest spirits in 32mm scale for fantasy mass-battle and skirmish tabletop wargames. "
        "Agile infantry units include Deer Sisters on Foot, Gaelic Wood Elf Rangers, Forest Scouts, and dynamic War Dancers ready to hold woodland paths or ambush advancing regiments.",
        "Leadership and monstrous allies elevate the army with the Forest Queen, Elder Druid, Tree Revenants, Treemen, a towering Tree Giant, and the Gaelic Wood Elf Forest Dragon. "
        "Every miniature is supplied as a print-ready digital STL file for resin 3D printing, and physical prints are available through Kyoushuneko's licensed Merchants."
    ),
    "Green Skins Army": (
        "The Green Skins Army collection pairs fierce armored orc warriors with agile snow goblins in 32mm scale for rank-and-file and skirmish fantasy tabletop wargames. "
        "Build sturdy infantry blocks from Black Orc Melee Units, Black Orc Command Groups, and Snow Goblin Archers, Warriors, and Spearmen for a mix of heavy shock troops and skirmishing missile fire.",
        "Hard-hitting characters, cavalry, and beasts lead the charge across the tabletop, featuring the Black Orc Warboss on foot and mounted, Rhino Mounts, Goblin Riders, a Mounted Goblin Warlord, and Female Goblin Mulan. "
        "Each unit downloads as a resin-printable STL file from MyMiniFactory, and physical prints can be ordered via Kyoushuneko's licensed Merchants."
    ),
    "High Elf": (
        "Kyoushuneko's High Elf collection offers an elegant 32mm fantasy army of disciplined infantry, sharp bowlines, and swift cavalry built for rank-and-file mass battles and skirmish tabletop games. "
        "Core and elite formations include Lion Warriors, Phoenix Warriors, Weapon Masters with Command Groups, Shadow Bow Sisters, Shadow Sword Sisters, and Shadow Brother Archers and Swordsmen.",
        "Mobile strike elements and chariots complete the roster with High Elf Dragon Cavalry, Dragon Cavalry Command Groups, Reaver Cavalry Archers, the High Elf Eagle Chariot, and the High Elf Lion Chariot. "
        "Every model is distributed as a print-ready digital STL for home resin 3D printing, with physical resin miniatures available worldwide from licensed Merchants."
    ),
    "Japanese Samurai": (
        "The Japanese Samurai collection is Kyoushuneko's largest 32mm fantasy and feudal Japanese range, spanning Late Sengoku Ashigaru levies, armored Onna-Musha, Ronin heroes, and Unicorn House Windrunners. "
        "Field rank-and-file blocks of Ashigaru Spearmen, Yumi Archers, and Swordsmen alongside Windrunner infantry, Command Groups, and alternate head packs for deep unit customization.",
        "Mounted elites, monsters, and characters include Atako Komoko the Atako Daimyo, Atako Cavalry War Maidens with horse mounts, the Mizuchi Water Dragon, and dedicated Samurai command figures suited for both mass-battle armies and skirmish warbands. "
        "All listings are print-ready digital STL files for resin 3D printing, and physical prints are available through Kyoushuneko's licensed Merchants."
    ),
    "Krishnev": (
        "The Krishnev collection brings a winter-hardened 32mm fantasy realm of northern infantry, armored cavalry, and frost magic to tabletop mass-battle and skirmish games. "
        "Hold the battle line with Krizhnev Kuzhak troops, Pole Arm Units, Arquebus gunners, and dedicated Command Groups built for ranked formations.",
        "Heavy cavalry and commanders deliver decisive counterattacks, led by Mounted Hussars, Heavy Horse Mounts, Bear Rider Command Groups, Armored Polar Bear Mounts, the Ice Witch Queen on foot, and the centerpiece Ice Witch Queen on Dragon. "
        "Every miniature is supplied as a digital STL file for resin 3D printing, or as physical prints through licensed Merchants."
    ),
    "Mongol Horde": (
        "The Mongol Horde collection captures the speed, mobility, and steppe warfare tradition of light cavalry for historical tabletop wargaming and skirmish battles. "
        "Every unit in the range is mounted, giving commanders a cohesive horse-archer and shock-cavalry force built around Light Cavalry Archers, Spearmen, and Swordsmen in dynamic riding poses.",
        "Lead the horde across open plains with the Mounted Mongol General and a full Light Cavalry Command Group to organize raids, feigned retreats, and decisive flanking maneuvers across the tabletop. "
        "All miniatures are delivered as print-ready digital STL files for home resin 3D printing, and hobbyists without a 3D printer can order physical prints from Kyoushuneko's licensed Merchants."
    ),
    "Ordo Luminis": (
        "Ordo Luminis is a 32mm fantasy order of devoted battle maidens, disciplined knights, and arcane leaders designed for rank-and-file mass battles and skirmish tabletop wargames. "
        "Anchor your battle line with Sword & Shield and Spear & Shield infantry, Crossbow Maidens, disciplined Archers, and a dedicated Ordo Luminis Command Group.",
        "Strike hard on the flanks with Knight Cavalry Lancers and a mounted Command Group, supported by standout character heroes including Lady Johna in multiple knight poses, Lady Meril, and the Wizard Maiden. "
        "Each kit downloads as a print-ready digital STL file for home resin 3D printers, with physical resin prints available worldwide from Kyoushuneko's licensed Merchants."
    ),
    "Russian Modern Warfare": (
        "The Russian Modern Warfare collection delivers characterful modern and post-apocalyptic Eastern European miniatures for skirmish tabletop games, narrative scenarios, and diorama builders. "
        "The infantry lineup features Russian Gopnik Gangsters across multiple distinct figure packs alongside armed Russian Mercenaries suited for gritty urban firefights, checkpoint ambushes, or survival encounters.",
        "Transport, cover, and unmistakable tabletop terrain flavor come from the Post-Apocalyptic Russian UAZ-452 Van, giving skirmish crews an iconic utility vehicle, troop carrier, or scenario objective piece on the board. "
        "Every model is available as a print-ready digital STL download on MyMiniFactory for home resin 3D printing, and physical resin prints can be sourced worldwide through licensed Merchants."
    ),
    "SCI-FI Bundle Set Collection": (
        "The SCI-FI Bundle Set Collection packages Kyoushuneko Miniatures' monthly 28mm Weird War WW2 and grimdark sci-fi STL releases into complete army drops at bundle value. "
        "Each monthly bundle brings together infantry squads, officers, heavy weapon teams, walkers, or armored vehicles from a single wave so you can print a playable force from one download.",
        "Recent bundles cover Soviet Siberian Phantoms and the Krepost Class Walker, German Luftwaffe High Command and Alien Invaders, British Far East Chindits & Steel, Imperial Japanese Navy Garrison waves, and USA Jetpack Troopers. "
        "All files are resin-printable STLs, with physical prints available through Kyoushuneko's licensed Merchants."
    ),
    "Scifi": (
        "The Sci-Fi collection brings together Kyoushuneko's weird-science allies, autonomous mechs, and grimdark specialist units for sci-fi and Weird War tabletop wargames. "
        "Highlights include the Alien Invader delegation—featuring UFO Fighters, Rifle Sentries, Pistol Escorts, Diplomatic Translators, and the Orb Staff Ambassador—alongside Chinese Mutant Synths armed with heavy weapons.",
        "Mechanized units expand the roster with the Scarab Recon Mech, Desert Mech Centipede, Heavy Titan Mech Burdagol, and Mecha Droids armed with power swords, autocannons, and heavy flamers. "
        "Every miniature is supplied as a print-ready STL download for home resin 3D printing, and physical resin prints are available worldwide from Kyoushuneko's licensed Merchants."
    ),
    "Shi Gun-Tai (Grimdark)": (
        "Shi Gun-Tai (Grimdark) combines disciplined trench-warfare infantry with heavy ordnance and armored vehicles for grimdark sci-fi tabletop wargames and siege scenarios. "
        "Build resilient gunlines with sniper teams, forward observers, shredder teams, and a full battery of heavy weapon crews operating Auto Cannons, Bolt Cannons, Laser Cannons, Stubber Cannons, and Heavy Mortars.",
        "Armored mobility and logistics support the advance with the SG-T Type 93 Armored Half-Truck, the Shi Gun-Tai Tank Carrier, and the Mushi Class SPAA Truck, giving commanders both transport and anti-air firepower. "
        "Every listing is distributed as a resin-printable digital STL file on MyMiniFactory, with physical resin prints available through Kyoushuneko's licensed Merchants."
    ),
    "Sikh Desert Raiders (Grimdark)": (
        "Sikh Desert Raiders (Grimdark) equips arid-world infantry squads, heavy weapon batteries, and abhuman muscle for grimdark sci-fi tabletop wargames and skirmish armies. "
        "Lead the force across hostile terrain with Officers and Infantry Squad Leaders guiding Bolter Gun troopers and Sniper specialists, backed by brutal melee and ranged Ogre squads.",
        "Long-range fire support and mechanized transport round out the army roster with five Heavy Artillery teams—Mortar, Stubber, Auto Cannon, Laser Cannon, and Bolt Cannon—plus the rugged Indian Pattern APC. "
        "All miniatures are supplied as print-ready digital STL files for home resin 3D printers, and physical resin prints can be ordered worldwide via Kyoushuneko's licensed Merchants."
    ),
    "Spanish Maid at Arms": (
        "Spanish Maid at Arms is a 32mm fantasy household regiment blending Renaissance pike-block warfare with spirited character design for rank-and-file and skirmish tabletop wargames. "
        "The core force centers on disciplined Pike Maids and a full Command Group, led onto the tabletop battlefield by heiress Lady Lucia and her loyal personal escort Carmella.",
        "Multiple optional head upgrade packs—including classic steel Morion Helmets plus playful Cat Ears and Bunny Ears variants—let hobbyists customize their regiment's character straight on the 3D printer build plate. "
        "Every file is provided as a print-ready digital STL for home resin 3D printing, with physical resin miniatures available through Kyoushuneko's licensed Merchants."
    ),
    "Vampire": (
        "The Vampire collection raises a gothic 32mm undead host of aristocratic commanders, skeletal regiments, and nocturnal beasts for fantasy mass-battle and skirmish tabletop wargames. "
        "Form the core of your horde with Skeleton Swordsmen, Spearmen, and Archers, supported on the flanks by fast packs of Undead Wolves, Vampire Bats, and Hell Bats.",
        "Iconic characters lead the midnight march across the tabletop, including Count Morgenstern, Lady Anastasia the Vampire Queen, Mistress Anyanka, Isnael the Undead King, Verne the Necromancer, and Hamelin the Sewer King. "
        "All models are delivered as digital STL files ready for home resin 3D printing, and physical resin prints are available worldwide through licensed Merchants."
    ),
    "Vikings Historical": (
        "The Vikings Historical range delivers rugged 32mm Norse shieldwall warriors suited for dark-age historical battles, raiding parties, and fantasy tabletop skirmish games. "
        "The set focuses on versatile infantry armed with Spear & Shield and Axe & Shield across multiple distinct combat poses so warbands look natural ranked up in a shieldwall or spread across a coastal raid.",
        "Each miniature is sculpted with crisp cloak folds, wooden shield grain, chainmail, and weapon detail for straightforward resin 3D printing and rewarding tabletop painting. "
        "Download the print-ready STL files directly on MyMiniFactory for home printing, or order physical resin prints worldwide through Kyoushuneko's licensed Merchants."
    ),
    "WW2 Australia": (
        "Kyoushuneko's WW2 Australia range brings 28mm Pacific-theatre historical and Weird War Australian forces to tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Build infantry platoons from Australian Pacific Infantry and Pacific Commando squads with Riflemen, LMG, Anti-Tank, PIAT, Medic, and NCO teams, plus interchangeable head packs including goggled and heavy-armored variants.",
        "Reinforce your platoon with Australian Light Recon Bush Walkers across multiple poses, Cruiser and Vickers medium tanks, and iconic commanders such as General Thomas Blamey and Sgt. Kelly. "
        "Every model is supplied as a print-ready 28mm STL file for home resin printing, and physical prints are available from Kyoushuneko's licensed Merchants."
    ),
    "WW2 Chinese NRA / Nationalists": (
        "The WW2 Chinese NRA / Nationalists collection offers 28mm historical and Weird War miniatures for Second Sino-Japanese War and alternate-history tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Core infantry and mounted forces include Nationalist riflemen, SMG and LMG teams, Pack Mule supply teams, and Chinese NRA Cavalry armed with rifles, SMGs, and dadao swords.",
        "Armored and artillery support adds an M116 Howitzer, Vickers 6-Ton and Panzer I light tanks, and the Carro Veloce L33 tankette—plus Weird War Chinese Mutant Synths armed with heavy weapons. "
        "All kits download as resin-ready 28mm STLs, with physical prints available through licensed Merchants."
    ),
    "WW2 Finland": (
        "WW2 Finland combines 28mm Winter War historical infantry with frost-powered Weird War units designed for tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Field Finnish riflemen, Kahru 42 Commando squads, sniper teams, mortar crews, Snow Monotrack Scout Riders, and historical hero Simo Häyhä (the White Death).",
        "On the Weird War front, unleash Ice Shock Troopers, Frost Seers, Ice Trolls, Professor Väänänen, and the towering Sisu Ice Golem alongside light tanks and walkers to hold frozen objectives. "
        "Every listing is delivered as a print-ready 28mm digital STL file for home resin 3D printers, while players without a printer can order physical prints from licensed Merchants."
    ),
    "WW2 German Army": (
        "The WW2 German Army collection delivers 28mm Weird War and historical miniatures designed for tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Strike from the shadows with Night Stalkers equipped with SMGs, assault rifles, LMGs, and Panzerfausts, alongside Vampiric Werebat Mutants, sniper teams, and Rift Blood Commandos.",
        "Command, armor, and aerial weird-science elements expand the roster with Luftwaffe High Command officers, Female Auxiliaries, Spider Tanks, a twin-cannon Luftwaffe Flying Saucer, and cross-listed Alien Invader delegation units. "
        "Every model is supplied as a print-ready 28mm STL file for resin 3D printing, and physical resin prints can be purchased through Kyoushuneko's licensed Merchants."
    ),
    "WW2 Great Britain": (
        "Kyoushuneko's WW2 Great Britain range equips 28mm Far East Chindits, historical infantry, and mechanical walkers for tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Field EM-2 Bullpup riflemen, LMG, MMG, sniper, PIAT, anti-tank rifle, bazooka, and Heavy Tesla Rifle teams, plus characterful support such as a Corgi dog handler team.",
        "Armored walker firepower anchors the line with the Rhino Class Medium Assault Walker, Badger and Mongoose walkers, and four Mobile Automaton variants covering skirmisher, artillery, anti-tank, and anti-aircraft roles. "
        "All miniatures are distributed as print-ready, resin-printable 28mm digital STL files, with physical resin prints offered worldwide by Kyoushuneko's licensed Merchants."
    ),
    "WW2 Imperial Japan": (
        "The WW2 Imperial Japan collection spans 28mm Imperial Japanese Army and IJN Naval Garrison historical and Weird War forces compatible with Bolt Action and Konflikt '47. "
        "Build assault platoons with riflemen, SMG, LMG, Type 93 HMG, anti-tank, Panzerschreck, and Compression Rifle teams alongside Armored Assault Units and stealthy Assault Shadow Ninja.",
        "Naval leadership, artillery, and heavy walkers crown the range, featuring Marshal Admiral Yamamoto, IJN officers and NCOs, Type 91 howitzers, and the amphibious Type 9 Ika Naval Walker. "
        "Every unit downloads as a print-ready 28mm STL file for home resin 3D printing, and physical prints are available through Kyoushuneko's licensed Merchants."
    ),
    "WW2 India": (
        "The WW2 India range provides a focused 28mm Indian Sikh Infantry force built for historical tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Assemble complete infantry platoons with NCOs, Forward Scouts, SMG and LMG squads, Sniper and Mortar teams, HMG crews, Flamethrowers, and PIAT and Anti-Tank teams, plus spare Indian Sikh head packs for kitbashing.",
        "Mechanized transport comes from the Indian Pattern Carrier, giving your infantry mobile cover and reliable fire support across desert or Far East tabletops. "
        "Every file is provided as a print-ready 28mm digital STL for home resin 3D printing, with physical resin prints available worldwide via licensed Merchants."
    ),
    "WW2 Papuan New Guinea": (
        "The WW2 Papuan New Guinea collection brings 28mm Pacific-theatre Papuan Infantry Battalion miniatures to historical tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "The range covers essential jungle-patrol infantry squads including Riflemen, SMG teams, a dedicated Medic team, and three distinct Papuan Infantry NCO poses for platoon leadership.",
        "Ideal as an independent jungle patrol force or as an allied detachment fighting alongside Australian Pacific Infantry and Commandos, every figure is sculpted for crisp detail at 28mm scale on home resin printers. "
        "Download the print-ready digital STL files directly on MyMiniFactory, or order physical resin miniatures worldwide through Kyoushuneko's licensed Merchants."
    ),
    "WW2 Soviet": (
        "Kyoushuneko's WW2 Soviet range pairs 28mm Weird War shock troops and historical Red Army specialists for tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Deploy hooded Siberian Phantoms with SMGs, assault rifles, RPGs, and NCOs alongside Maidens of War infantry, Commissars, snipers, flamethrowers, and Sound Cannon teams.",
        "Heavy support and armor bring unmistakable Soviet Weird War muscle to the tabletop, featuring Armored Assault Bears, T-34 and T-26 tanks, anti-tank guns, and the massive Krepost Class Super Heavy Walker. "
        "All miniatures are delivered as print-ready 28mm digital STL files for resin 3D printing, and physical resin prints can be ordered through licensed Merchants."
    ),
    "WW2 USA": (
        "The WW2 USA collection brings 28mm USMC historical squads and Weird War airborne shock troops to tabletop wargames compatible with Bolt Action and Konflikt '47. "
        "Field Jetpack Troopers armed with rifles, SMGs, machine guns, bazookas, flamethrowers, and grenades alongside USMC BAR riflemen, combat shotgun teams, and historical photojournalist Catherine Leroy.",
        "Vehicle, armor, and ordnance support rounds out the force with an M3 105mm Howitzer, a USMC Military Jeep, a Sherman tank, and a Heavy Assault Walker. "
        "Every listing is supplied as a print-ready 28mm STL file for home resin 3D printing, and physical prints are available through Kyoushuneko's licensed Merchants."
    ),
}

# Match each faction to its corresponding monthly release bundle(s) in the catalog.
RELEASE_MATCHERS = {
    "WW2 Soviet": re.compile(r"\bsoviet\b", re.I),
    "WW2 German Army": re.compile(r"\bgerman\b|\bluftwaffe\b|\bnight\s+stalker", re.I),
    "WW2 Great Britain": re.compile(r"\bbritish\b|\bchindit", re.I),
    "WW2 Imperial Japan": re.compile(r"\bimperial\s+japanese|\bijn\b|\bjapanese\s+weird\s+war|\bassault\s+shadow\s+ninja", re.I),
    "WW2 Finland": re.compile(r"\bfinnish\b|\bfinland\b", re.I),
    "WW2 USA": re.compile(r"\busa\b|\busmc\b|\bjetpack\s+troopers", re.I),
    "WW2 Australia": re.compile(r"\baustralia|\baustralian\b", re.I),
    "WW2 Chinese NRA / Nationalists": re.compile(r"\bchinese\s+nra\b|\bnationalist", re.I),
    "WW2 India": re.compile(r"\bindia\b|\bindian\s+sikh", re.I),
    "WW2 Papuan New Guinea": re.compile(r"\bpapuan\b", re.I),
    "Japanese Samurai": re.compile(r"\bsamurai\b|\bashigaru\b|\bunicorn\s+house|\bonna[\s-]?musha", re.I),
    "Chinese Cathay": re.compile(r"\bcathay\b", re.I),
    "Araby": re.compile(r"\baraby\b", re.I),
    "Fantasy Dwarf": re.compile(r"\bdwarf\b(?!.*cyberpunk|.*space)", re.I),
    "Gaelic Wood Elf": re.compile(r"\bgaelic\b|\bwood\s+elv", re.I),
    "High Elf": re.compile(r"\bhigh\s+elf|\bhigh\s+elves", re.I),
    "Ordo Luminis": re.compile(r"\bordo\s+luminis\b", re.I),
    "Spanish Maid at Arms": re.compile(r"\bspanish\s+maid\s+at\s+arms\b", re.I),
    "Amazon Fantasy": re.compile(r"\bamazon\b", re.I),
    "Green Skins Army": re.compile(r"\bgreen\s+skin|\borc\b|\bsnow\s+goblin", re.I),
    "Vampire": re.compile(r"\bvampire\b|\bundead\b", re.I),
    "Krishnev": re.compile(r"\bkrishnev\b|\bkrizhnev\b", re.I),
    "Cyberpunk Dwarves (Grimdark)": re.compile(r"\bcyberpunk\s+dwarf|\bspace\s+dwarf|\bsquat\b", re.I),
    "Cyberpunk Green Skins (Grimdark)": re.compile(r"\bcyberpunk\s+green|\bspace\s+goblin", re.I),
    "Shi Gun-Tai (Grimdark)": re.compile(r"\bshi\s+gun[\s-]?tai\b", re.I),
    "Sikh Desert Raiders (Grimdark)": re.compile(r"\bsikh\s+desert\s+raider|\bdesert\s+sikh", re.I),
    "Russian Modern Warfare": re.compile(r"\brussian\s+gopnik|\brussian\s+modern", re.I),
    "Mongol Horde": re.compile(r"\bmongol\b", re.I),
    "Vikings Historical": re.compile(r"\bviking", re.I),
}

# Intro text per category. Compatibility language follows the studio's IP rules:
# Bolt Action / Konflikt '47 for WW2 only; no Games Workshop names anywhere.
CATEGORY_COPY = {
    "WW2": ("WW2 STL miniatures",
            "historical and Weird War WW2 miniatures for 28mm tabletop wargames, "
            "compatible with Bolt Action and Konflikt '47"),
    "Sci-Fi": ("Sci-Fi STL miniatures",
               "grimdark sci-fi infantry, heroes and vehicles for sci-fi wargaming"),
    "Fantasy": ("Fantasy STL miniatures",
                "32mm Fantasy wargaming army miniatures: rank-and-file regiments, "
                "command groups and heroes for mass-battle and skirmish games"),
    "Historical": ("Historical STL miniatures", "historical wargaming miniatures"),
    "Modern Warfare": ("Modern Warfare STL miniatures",
                       "modern warfare operators and squads for skirmish games"),
    "Bundles": ("Monthly release bundles",
                "complete monthly release bundles: a whole army drop in one download"),
    "Other": ("Free & other STL miniatures", "3D-printable tabletop miniatures"),
}


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "collection"


def esc(s):
    return html.escape(str(s or ""), quote=True)


def load_products():
    h = (ROOT / "gallery" / "index.html").read_text(encoding="utf-8")
    m = re.search(r"allProducts = (\[.*?\]);\r?\n", h, re.S)
    products = json.loads(m.group(1))
    categories, _ = catalog_categories(products)
    col_to_cat = {col: cat for cat, cols in categories.items() for col in cols}
    for p in products:  # same rule as the gallery: monthly release bundles live under Bundles
        col, cat = normalize_release_bundle(p.get("name"), p.get("collection"), p.get("category"))
        if col != (p.get("collection") or ""):
            p["collection"] = col
            p["category"] = cat
    for p in products:
        p["product_path"] = product_path(p)
    for p in products:
        raw_cols = product_collections(p)
        p["nav_categories"] = {col_to_cat.get(c) for c in raw_cols}
        p["gallery_collection"] = raw_cols[0] if raw_cols else (p.get("collection") or "")
        cols = product_collections(p, display=True)
        p["collections"] = cols
        if cols:
            p["collection"] = cols[0]
        elif p.get("collection") in DISPLAY_NAME:
            p["collection"] = DISPLAY_NAME[p["collection"]]
    return products


def load_csv_descriptions():
    """Load product descriptions from kyoushuneko_products.csv without bloating gallery/index.html."""
    csv_path = ROOT / "kyoushuneko_products.csv"
    if not csv_path.is_file():
        return {}
    out = {}
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            url = (row.get("url") or "").strip()
            desc = (row.get("description") or "").strip()
            if url and desc:
                out[url] = desc
    return out


def price_label(p):
    if str(p.get("is_free")) == "True" or p.get("price") in ("0", "0.00", "", None):
        return "Free"
    return f"${float(p['price']):.2f}"


def page(title, description, canonical, body, jsonld=None, disclaimer=None):
    ld_payload = json.dumps(jsonld, ensure_ascii=False).replace("<", "\\u003c") if jsonld else ""
    ld = f'<script type="application/ld+json">{ld_payload}</script>' if ld_payload else ""
    note = disclaimer or "Bolt Action and Konflikt '47 are trademarks of Warlord Games. Kyoushuneko Miniatures is an independent studio, not affiliated with or endorsed by Warlord Games."
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:image" content="{SITE_URL}/icons/icon-512.png">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/icons/icon-32.png?v=2">
<link rel="apple-touch-icon" href="/icons/icon-180.png?v=2">
{HEADER_CSS}
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:Barlow,system-ui,sans-serif;font-size:18px;color:#141516;background:#fff;line-height:1.6}}
a{{color:inherit}}
main{{max-width:1200px;margin:0 auto;padding:28px 24px 60px}}
.crumbs{{font-size:15px;color:#4b5056;margin-bottom:10px}} .crumbs a{{color:#4b5056;display:inline-flex;align-items:center;min-height:44px}}
h1{{font-family:Oswald,sans-serif;font-size:clamp(30px,4vw,40px);line-height:1.15;text-transform:uppercase;letter-spacing:.01em}}
h2{{font-family:Oswald,sans-serif;font-size:24px;text-transform:uppercase;margin:36px 0 12px;border-bottom:2px solid #e02020;display:inline-block}}
.lead{{max-width:760px;margin:12px 0 14px;color:#2c2f33;font-size:18px}}
.faction-intro{{max-width:780px;margin:12px 0 18px;color:#2c2f33;font-size:18px;line-height:1.6}}
.faction-intro p+p{{margin-top:10px}}
.faction-meta{{font-size:15px;color:#4b5056;margin:6px 0 16px}}
.cta{{display:flex;gap:10px;flex-wrap:wrap;margin:10px 0 18px}}
.btn{{display:inline-flex;align-items:center;justify-content:center;min-height:44px;font-family:Oswald,sans-serif;text-transform:uppercase;font-size:16px;letter-spacing:.04em;padding:10px 18px;border:2px solid #e02020;text-decoration:none;border-radius:3px}}
.btn.red{{background:#c9231d;color:#fff}} .btn:hover{{background:#aa1c17;color:#fff;border-color:#aa1c17}}
.btn.green{{background:#15743b;border-color:#15743b;color:#fff}} .btn.green:hover{{background:#105e2f;border-color:#105e2f}}
.section-nav{{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 6px;padding:0;align-items:center}}
.section-nav-label{{font-family:Oswald,sans-serif;font-size:14px;letter-spacing:.06em;text-transform:uppercase;color:#4b5056;margin-right:4px}}
.section-nav a{{display:inline-flex;align-items:center;min-height:44px;font-family:Oswald,sans-serif;font-size:15px;letter-spacing:.03em;text-transform:uppercase;text-decoration:none;padding:6px 14px;border:1px solid #8a9096;border-radius:3px;background:#fff}}
.section-nav a:hover{{border-color:#e02020;color:#c9231d}}
.faction-about{{margin-top:36px;padding-top:24px;border-top:1px solid #dcdcdc}}
.faction-about h2{{margin-top:0}}
.unit-group{{margin-top:10px}}
.unit-group h2 .group-count{{font-size:16px;font-weight:400;color:#4b5056;margin-left:6px}}
.release-band{{margin-top:24px;padding:16px 18px;background:#f7f7f6;border:1px solid #d8dada;border-left:4px solid #c9231d;border-radius:4px}}
.release-band h2{{margin:0 0 8px;font-size:21px}}
.release-band p{{font-size:17px;color:#2c2f33;margin-bottom:10px}}
.release-links{{display:flex;flex-wrap:wrap;gap:8px;list-style:none}}
.release-links a{{display:inline-flex;align-items:center;min-height:44px;padding:8px 14px;border:1px solid #8a9096;border-radius:3px;background:#fff;text-decoration:none;font-size:15px;font-weight:500}}
.release-links a:hover{{border-color:#e02020;color:#c9231d}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(235px,1fr));gap:16px;margin-top:14px}}
.card{{background:#fff;border:1px solid #dcdcdc;border-radius:4px;overflow:hidden;display:flex;flex-direction:column;transition:transform .18s,border-color .18s,box-shadow .18s}}
.card:hover{{transform:translateY(-2px);border-color:#e02020;box-shadow:0 4px 20px rgba(224,32,32,0.12)}}
.card-img-wrap{{position:relative;width:100%;aspect-ratio:1;overflow:hidden;background:#efefef}}
.card-img{{width:100%;height:100%;object-fit:cover;display:block;transition:transform .3s}}
.card:hover .card-img{{transform:scale(1.05)}}
.card-body{{padding:12px 14px 14px;border-top:1px solid #dcdcdc;display:flex;flex-direction:column;flex:1}}
.card-collection{{font-size:14px;font-family:Oswald,sans-serif;letter-spacing:.05em;color:#b5201a;margin-bottom:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-transform:uppercase}}
.card-name{{font-size:17px;font-weight:500;line-height:1.3;margin-bottom:8px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:44px}}
.card-date{{font-size:14px;color:#4b5056;margin-bottom:6px;letter-spacing:.02em}}
.card-footer{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:auto;flex-wrap:wrap}}
.card-price{{font-family:Oswald,sans-serif;font-size:17px;font-weight:700}}
.card-price.free{{color:#b5201a;font-size:16px}}
.mmf-btn{{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 16px;background:#c9231d;color:#fff;font-family:Oswald,sans-serif;font-size:15px;letter-spacing:.05em;text-decoration:none;border-radius:2px;transition:background .15s;white-space:nowrap;text-transform:uppercase}}
.mmf-btn:hover{{background:#aa1c17}}
@media(max-width:480px){{.grid{{grid-template-columns:1fr;gap:14px}}}}
.cats{{margin-top:28px;display:flex;flex-direction:column;gap:12px}}
details.cat{{border:1px solid #dcdcdc;border-radius:4px;background:#fff}}
details.cat[open]{{border-color:#e02020}}
details.cat summary{{list-style:none;cursor:pointer;display:flex;align-items:center;gap:14px;min-height:56px;padding:16px 18px;user-select:none}}
details.cat summary::-webkit-details-marker{{display:none}}
details.cat summary:hover{{background:#fafafa}}
.cat-name{{font-family:Oswald,sans-serif;font-weight:700;font-size:22px;text-transform:uppercase;letter-spacing:.01em}}
.cat-meta{{color:#4b5056;font-size:15px}}
.chev{{margin-left:auto;font-size:26px;line-height:1;color:#e02020;transition:transform .2s;transform:rotate(90deg)}}
details.cat[open] .chev{{transform:rotate(-90deg)}}
details.cat .cols{{padding:0 18px 18px}}
.cols{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;margin-top:6px}}
.col{{display:flex;gap:12px;align-items:center;border:1px solid #dcdcdc;border-radius:4px;padding:10px 12px;min-height:76px;text-decoration:none}}
.col:hover{{border-color:#e02020}}
.col img{{width:64px;height:64px;object-fit:cover;border-radius:3px;background:#f5f5f5;flex-shrink:0}}
.col b{{font-family:Oswald,sans-serif;font-size:18px;font-weight:500;display:block;line-height:1.25}} .col span{{font-size:15px;color:#4b5056}}
footer{{border-top:1px solid #dcdcdc;padding:24px;font-size:15px;color:#4b5056;text-align:center}}
footer a{{display:inline-flex;align-items:center;min-height:44px;padding:0 4px}}
footer small{{display:inline-block;font-size:14px;margin-top:4px}}
html[data-theme="dark"]{{color-scheme:dark}}
html[data-theme="dark"] body{{background:#121417;color:#eceef0}}
html[data-theme="dark"] .crumbs,html[data-theme="dark"] .crumbs a{{color:#c2c7ce}}
html[data-theme="dark"] .lead,html[data-theme="dark"] .faction-intro,html[data-theme="dark"] .release-band p{{color:#d6dae0}}
html[data-theme="dark"] .faction-meta,html[data-theme="dark"] .unit-group h2 .group-count,html[data-theme="dark"] .section-nav-label{{color:#c2c7ce}}
html[data-theme="dark"] .release-band{{background:#1a1d21;border-color:#2a2e33}}
html[data-theme="dark"] .faction-about{{border-top-color:#2a2e33}}
html[data-theme="dark"] .section-nav a,html[data-theme="dark"] .release-links a{{background:#121417;border-color:#5a6068;color:#eceef0}}
html[data-theme="dark"] .section-nav a:hover,html[data-theme="dark"] .release-links a:hover{{border-color:#e02020;color:#ff827a}}
html[data-theme="dark"] .btn:not(.red):not(.green){{color:#eceef0;border-color:#e02020;background:transparent}}
html[data-theme="dark"] .btn:not(.red):not(.green):hover{{background:#c9231d;color:#fff}}
html[data-theme="dark"] .card,html[data-theme="dark"] details.cat,html[data-theme="dark"] .col{{background:#1a1d21;border-color:#2a2e33;color:#eceef0}}
html[data-theme="dark"] .card-img-wrap,html[data-theme="dark"] .col img{{background:#23272d}}
html[data-theme="dark"] .card-body{{border-top-color:#2a2e33}}
a:focus-visible,summary:focus-visible{{outline:2px solid #b5201a;outline-offset:2px}}
.card-img-wrap:focus-visible,.card .mmf-btn:focus-visible{{outline-offset:-2px}}
html[data-theme="dark"] a:focus-visible,html[data-theme="dark"] summary:focus-visible{{outline-color:#ff827a}}
html[data-theme="dark"] .card-collection,html[data-theme="dark"] .card-price.free,html[data-theme="dark"] .chev{{color:#ff827a}}
html[data-theme="dark"] .card-date,html[data-theme="dark"] .cat-meta,html[data-theme="dark"] .col span{{color:#c2c7ce}}
html[data-theme="dark"] details.cat summary:hover{{background:#22262c}}
html[data-theme="dark"] details.cat[open],html[data-theme="dark"] .col:hover,html[data-theme="dark"] .card:hover{{border-color:#e02020}}
html[data-theme="dark"] footer{{border-top-color:#2a2e33;color:#c2c7ce}}
</style>
{ld}
<link rel="stylesheet" href="/assets/fonts.css">
<link rel="stylesheet" href="/assets/privacy.css?v=4">
<script src="/assets/privacy.js" defer></script>
</head>
<body>
{header_html("/factions/")}
<main>
{body}
</main>
<footer>Kyoushuneko Miniatures: 3D-printable STL tabletop miniatures. Files available on
<a href="{PATREON}" rel="noopener">Patreon</a> and <a href="{MMF_PROFILE}" rel="noopener">MyMiniFactory</a>.
Browse our <a href="/blog/">Blog &amp; archive</a> and <a href="/releases/">Monthly releases</a>.<br>
<small>{html.escape(str(note), quote=False)}</small>
<nav class="legal-links" aria-label="Legal">
  <a href="/privacy-policy/">Privacy Policy</a>
  <a href="/cookie-policy/">Cookie Policy</a>
  <a href="/legal-notice/">Legal Notice (Aviso Legal)</a>
  <a href="/cookie-policy/#cookie-settings" data-cookie-settings>Cookie Settings</a>
</nav>
</footer>
</body>
</html>
"""


def product_card(p, free_samples=False):
    free = price_label(p) == "Free"
    price = ('<span class="card-price free">FREE</span>' if free
             else f'<span class="card-price">{price_label(p)}</span>')
    action = "Download free STL" if free_samples and free else "Get STL"
    date = ""
    if p.get("published_at"):
        try:
            dt = datetime.fromisoformat(p["published_at"].replace("Z", "+00:00"))
            date = f"{dt.strftime('%b')} {dt.day}, {dt.year}"
        except ValueError:
            pass
    detail_url = p["product_path"] or p["url"]
    display_name = public_name(p["name"])
    return (f'<div class="card"><a class="card-img-wrap" href="{esc(detail_url)}" style="display:block">'
            f'<img class="card-img" src="{esc(p["image_url"])}" alt="{esc(display_name)} STL miniature" loading="lazy"></a>'
            f'<div class="card-body"><div class="card-collection">{esc(p.get("collection") or "")}</div>'
            f'<div class="card-name"><a href="{esc(detail_url)}">{esc(display_name)}</a></div>'
            + (f'<div class="card-date">{date}</div>' if date else "")
            + f'<div class="card-footer">{price}<a class="mmf-btn" href="{esc(p["url"])}" rel="noopener">{action}</a></div>'
            f'</div></div>')


def group_faction_items(col, items, cat, free_samples=False):
    """Group a faction's items into ordered (heading, slug, items) tuples for H2 sections."""
    if free_samples:
        return [("Free STL sample miniatures", "free-samples", items)]
    if cat == "Bundles":
        by_year = defaultdict(list)
        for p in items:
            m = re.search(r"\b(202[0-9])\b", p.get("name", ""))
            yr = m.group(1) if m else (p.get("published_at", "")[:4] or "Other")
            label = f"{yr} Monthly Releases" if yr.isdigit() and int(yr) >= 2024 else "Earlier Releases"
            by_year[label].append(p)
        order = sorted(
            [k for k in by_year if k != "Earlier Releases"],
            reverse=True,
        )
        if "Earlier Releases" in by_year:
            order.append("Earlier Releases")
        return [(label, slugify(label), by_year[label]) for label in order]

    buckets = defaultdict(list)
    for p in items:
        buckets[classify_unit_type(public_name(p.get("name", "")), col)].append(p)

    groups = []
    for label in UNIT_TYPE_ORDER:
        if buckets.get(label):
            groups.append((label, slugify(label), buckets[label]))
    for label, group_items in buckets.items():
        if label not in UNIT_TYPE_ORDER and group_items:
            groups.append((label, slugify(label), group_items))
    return groups


def render_faction_sections(groups, free_samples=False):
    """Render optional jump-nav + H2 unit-type sections."""
    nav_html = ""
    if len(groups) >= 2:
        links = "".join(
            f'<a href="#{esc(gid)}">{esc(label)} ({len(gitems)})</a>'
            for label, gid, gitems in groups
        )
        nav_html = (
            f'<nav class="section-nav" aria-label="Jump to unit type">'
            f'<span class="section-nav-label">Jump to:</span>{links}</nav>'
        )
    sections = []
    for label, gid, gitems in groups:
        cards = "".join(product_card(p, free_samples=free_samples) for p in gitems)
        sections.append(
            f'<section class="unit-group" id="{esc(gid)}" aria-labelledby="h-{esc(gid)}">'
            f'<h2 id="h-{esc(gid)}">{esc(label)} <span class="group-count">({len(gitems)})</span></h2>'
            f'<div class="grid">{cards}</div></section>'
        )
    return nav_html + "".join(sections)


def matching_releases(col, all_bundles):
    """Return up to 3 matching monthly release bundles (newest first) for a faction."""
    pat = RELEASE_MATCHERS.get(col)
    if not pat:
        return []
    matches = [b for b in all_bundles if b.get("product_path") and pat.search(b.get("name", ""))]
    return matches[:3]


def render_release_band(col, slug, cat, bundles):
    """Render a 'Monthly release bundles' link block when matching bundles or archive pages exist."""
    prev_rel = f"/previous-releases/ww2/{slug}/" if cat == "WW2" and (ROOT / "previous-releases" / "ww2" / slug / "index.html").is_file() else ""
    if not bundles and not prev_rel:
        return ""
    clean_col = clean_collection_label(col)
    items_html = "".join(
        f'<li><a href="{esc(b["product_path"])}">{esc(public_name(b["name"]))}</a></li>'
        for b in bundles
    )
    if prev_rel:
        items_html += f'<li><a href="{esc(prev_rel)}">Full {esc(clean_col)} release archive &rarr;</a></li>'
    return (
        f'<section class="release-band" aria-labelledby="monthly-releases">'
        f'<h2 id="monthly-releases">Matching monthly release bundles</h2>'
        f'<p>Prefer a full army wave in one download? Browse the matching monthly STL release bundles for {esc(clean_col)}:</p>'
        f'<ul class="release-links">{items_html}</ul></section>'
    )


def snapshot_existing_hashes():
    """Capture current on-disk HTML hashes before regenerating factions/ and products/."""
    hashes = {}
    for base in ("factions", "products"):
        folder = ROOT / base
        if not folder.is_dir():
            continue
        hub = folder / "index.html"
        if hub.is_file():
            hashes[f"/{base}/"] = page_html_hash(hub)
        for index in folder.glob("*/index.html"):
            route = "/" + index.parent.relative_to(ROOT).as_posix() + "/"
            hashes[route] = page_html_hash(index)
    return hashes


def _safe_faction_str(override, field, slug):
    val = override.get(field)
    if not isinstance(val, str):
        return ""
    cleaned = " ".join(val.split()).strip()
    if not cleaned:
        return ""
    if is_restricted_text(cleaned):
        print(f"WARNING: skipped restricted override {field!r} for faction {slug}", file=sys.stderr)
        return ""
    return cleaned


def _safe_faction_intro(override, slug):
    raw = override.get("intro")
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, list):
        items = raw
    else:
        return None
    out = []
    for item in items:
        if not isinstance(item, str):
            continue
        cleaned = " ".join(item.split()).strip()
        if not cleaned:
            continue
        if is_restricted_text(cleaned):
            print(f"WARNING: skipped restricted override intro for faction {slug}", file=sys.stderr)
            return None
        out.append(cleaned)
    return tuple(out) if out else None


def main():
    prev_hashes = snapshot_existing_hashes()
    known_dates = load_page_dates(ROOT)
    seo_overrides = load_seo_overrides(ROOT)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    products = load_products()


    csv_descriptions = load_csv_descriptions()
    primary_by_col = defaultdict(list)
    by_col = defaultdict(list)
    seen_in_col = defaultdict(set)
    product_factions = defaultdict(list)
    for p in products:
        url = p["url"]
        if p.get("collection"):
            primary_by_col[p["collection"]].append(p)
        for col in p.get("collections") or ([p["collection"]] if p.get("collection") else []):
            if url not in seen_in_col[col]:
                seen_in_col[col].add(url)
                by_col[col].append(p)
                product_factions[url].append(col)

    # Fallback map for secondary-only collections (e.g. FREE STL if all freebies also belong to a faction)
    fallback_col_cat = {}
    for gcat, gcols in GALLERY_CATEGORY_MAP.items():
        seo_cat = "Other" if gcat == "Free STL" else gcat
        for gcol in gcols:
            fallback_col_cat[DISPLAY_NAME.get(gcol, gcol)] = seo_cat

    # Collection -> category (majority vote of primary products so guest models never skew a page's category)
    col_cat = {}
    for col in by_col:
        primary_items = primary_by_col.get(col)
        if primary_items:
            cats = Counter(p.get("category") or "Other" for p in primary_items)
            col_cat[col] = cats.most_common(1)[0][0]
        else:
            col_cat[col] = fallback_col_cat.get(col, "Other")
        if col_cat[col] not in CATEGORY_COPY:
            CATEGORY_COPY[col_cat[col]] = CATEGORY_COPY["Other"]
            CATEGORY_ORDER.insert(-1, col_cat[col])

    # Cross-list fallback for models still tagged in one MMF collection (deduped against multi-collection)
    for p in products:
        url = p["url"]
        for pat, target in CROSS_LIST:
            if target in by_col and url not in seen_in_col[target] and pat.search(p.get("name", "")):
                seen_in_col[target].add(url)
                by_col[target].append(p)
                product_factions[url].append(target)

    # All monthly release bundles sorted newest-first for cross-linking
    all_bundles = sorted(
        by_col.get("SCI-FI Bundle Set Collection", []) + by_col.get("Fantasy Bundle Set Collection", []),
        key=lambda p: p.get("published_at", ""),
        reverse=True,
    )

    # Fresh output folder every run so removed collections disappear.
    out_dir = ROOT / "factions"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir()

    pages = []  # (url, lastmod)
    hub_sections = defaultdict(list)
    hub_cat_urls = defaultdict(set)
    faction_meta = {}

    for col, items in sorted(by_col.items()):
        if col in SEO_EXCLUDE or len(items) < MIN_ITEMS:
            continue
        items.sort(key=lambda p: p.get("published_at", ""), reverse=True)
        cat = col_cat[col]
        noun, blurb = CATEGORY_COPY[cat]
        slug = PRESERVED_SLUGS.get(col) or slugify(col)
        url = f"{SITE_URL}/factions/{slug}/"
        newest = items[0]
        clean_col = clean_collection_label(col)
        faction_ov = seo_overrides["factions"].get(slug) or {}
        short_intro = _safe_faction_str(faction_ov, "short_intro", slug) or FACTION_COPY.get(col, "")
        long_intro = _safe_faction_intro(faction_ov, slug) or FACTION_INTROS.get(col)
        matched_bundles = matching_releases(col, all_bundles)

        faction_meta[col] = {
            "slug": slug,
            "category": cat,
            "items": items,
            "latest_bundle": matched_bundles[0] if matched_bundles else None,
        }

        is_dnd = slug == "dungeons-and-dragons"
        if cat == "WW2":
            title = f"{clean_col}: Weird War & WW2 STL Miniatures, 28mm | Kyoushuneko"
            heading = f"{clean_col}: Weird War & WW2 STL miniatures"
        elif is_dnd:
            title = "Dungeons and Dragons-Compatible Fantasy STL Miniatures | Kyoushuneko"
            heading = "Dungeons and Dragons-compatible fantasy STL miniatures"
        else:
            title = f"{clean_col} STL Miniatures | Kyoushuneko"
            heading = f"{clean_col} STL miniatures"
        if is_dnd:
            desc = (f"{len(items)} 3D-printable fantasy RPG miniatures compatible with Dungeons and Dragons: "
                    f"{short_intro} Print-ready STL files.")[:300]
        elif short_intro:
            desc = (f"{short_intro} {len(items)} print-ready 28mm STL files, "
                    f"compatible with Bolt Action and Konflikt '47.")[:300]
        else:
            desc = (f"{len(items)} 3D-printable {clean_col} miniatures from Kyoushuneko: {blurb}. "
                    f"Print-ready STL files.")[:300]
        latest = newest.get("published_at", "")[:10]
        free_samples = slug == "free-stl"
        if free_samples:
            title = "Free STL Samples | Kyoushuneko"
            heading = "Free STL samples"
            desc = "Download free resin-printable STL samples from Kyoushuneko Miniatures."
        title = _safe_faction_str(faction_ov, "title", slug) or title
        heading = _safe_faction_str(faction_ov, "heading", slug) or heading
        desc = _safe_faction_str(faction_ov, "description", slug) or desc

        newest_name = public_name(newest["name"])
        newest_link = (
            f'<a href="{esc(newest["product_path"])}"><b>{esc(newest_name)}</b></a>'
            if newest.get("product_path")
            else f'<b>{esc(newest_name)}</b>'
        )
        meta_line = (
            f'<p class="faction-meta">{len(items)} print-ready STL listings · '
            f'Latest addition: {newest_link}{f" ({latest})" if latest else ""}.</p>'
        )

        top_lead = (
            f'<p class="lead">{len(items)} print-ready {esc(clean_col)} STL miniatures'
            f'{f" — {esc(blurb)}" if blurb else ""}.</p>'
        )
        if free_samples:
            top_lead = f'<p class="lead">{len(items)} free resin-printable STL samples to test print detail and quality.</p>'

        if long_intro:
            about_html = (
                f'<section class="faction-about" aria-labelledby="about-faction">'
                f'<h2 id="about-faction">About {esc(clean_col)}</h2>'
                f'<div class="faction-intro">'
                + "".join(f"<p>{esc(para)}</p>" for para in long_intro)
                + f'</div>{meta_line}'
                f'<div class="cta">'
                f'<a class="btn red" href="{PATREON}" rel="noopener">Join Patreon</a>'
                f'<a class="btn green" href="{MMF_TRIBES}" rel="noopener">Join MMF Tribes</a>'
                f'<a class="btn" href="/where-to-buy/">Buy physical prints</a>'
                f'</div></section>'
            )
        else:
            extra_blurb = f" {esc(short_intro)}" if short_intro else ""
            about_html = (
                f'<section class="faction-about" aria-labelledby="about-faction">'
                f'<h2 id="about-faction">About {esc(clean_col)}</h2>'
                f'<p class="faction-intro">{len(items)} 3D-printable {esc(clean_col)} miniatures: {esc(blurb)}.'
                f'{extra_blurb} Every file is print-ready for resin printing.</p>'
                f'{meta_line}'
                f'<div class="cta">'
                f'<a class="btn red" href="{PATREON}" rel="noopener">Join Patreon</a>'
                f'<a class="btn green" href="{MMF_TRIBES}" rel="noopener">Join MMF Tribes</a>'
                f'<a class="btn" href="/where-to-buy/">Buy physical prints</a>'
                f'</div></section>'
            )

        groups = group_faction_items(col, items, cat, free_samples=free_samples)
        sections_html = render_faction_sections(groups, free_samples=free_samples)
        release_html = render_release_band(col, slug, cat, matched_bundles)
        top_cta = (
            f'<div class="cta">'
            f'<a class="btn red" href="{PATREON}" rel="noopener">Join Patreon</a>'
            f'<a class="btn" href="/where-to-buy/">Buy physical prints</a>'
            f'</div>'
        )

        if free_samples:
            body = (
                f'<div class="crumbs"><a href="/factions/">Factions</a> › {esc(cat)}</div>\n'
                f'<h1>{esc(heading)}</h1>\n'
                f'{top_lead}\n{sections_html}\n{about_html}'
            )
        else:
            body = (
                f'<div class="crumbs"><a href="/factions/">Factions</a> › {esc(cat)}</div>\n'
                f'<h1>{esc(heading)}</h1>\n'
                f'{top_lead}\n{top_cta}\n{sections_html}\n{release_html}\n{about_html}'
            )

        item_list_elements = [
            {
                "@type": "ListItem",
                "position": i + 1,
                "url": (SITE_URL + p["product_path"]) if p.get("product_path") else p["url"],
                "name": public_name(p["name"]),
            }
            for i, p in enumerate(items)
        ]
        collection_schema_name = (
            "Dungeons and Dragons-Compatible Fantasy STL Miniatures"
            if is_dnd
            else f"{clean_col} STL Miniatures"
        )
        crumb_name = (
            "Dungeons and Dragons-Compatible Fantasy"
            if is_dnd
            else clean_col
        )
        jsonld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "CollectionPage",
                    "name": collection_schema_name,
                    "description": desc,
                    "url": url,
                    "isPartOf": {"@type": "WebSite", "name": "Kyoushuneko Miniatures", "url": SITE_URL + "/"},
                    "mainEntity": {
                        "@type": "ItemList",
                        "numberOfItems": len(items),
                        "itemListElement": item_list_elements,
                    },
                },
                {
                    "@type": "BreadcrumbList",
                    "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL + "/"},
                        {"@type": "ListItem", "position": 2, "name": "Factions", "item": SITE_URL + "/factions/"},
                        {"@type": "ListItem", "position": 3, "name": crumb_name, "item": url},
                    ],
                },
            ],
        }
        d = out_dir / slug
        d.mkdir(parents=True, exist_ok=True)
        dnd_note = (
            "Dungeons & Dragons is a trademark of Wizards of the Coast. "
            "Kyoushuneko Miniatures is an independent studio, not affiliated with or endorsed by Wizards of the Coast."
            if is_dnd
            else None
        )
        (d / "index.html").write_text(
            page(title, desc, url, body, jsonld, disclaimer=dnd_note),
            encoding="utf-8",
            newline="\n",
        )
        pages.append((url, latest))
        hub_sections[cat].append((clean_col, slug, len(items), newest))
        hub_cat_urls[cat].update(p["url"] for p in items)

    # Hub page
    total = len(products)
    blocks = []
    for cat in CATEGORY_ORDER:
        cols = hub_sections.get(cat)
        if not cols:
            continue
        noun = CATEGORY_COPY[cat][0]
        links = "".join(
            f'<a class="col" href="/factions/{slug}/"><img src="{esc(nw["image_url"])}" alt="{esc(col)}" loading="lazy">'
            f'<div><b>{esc(col)}</b><span>{n} miniatures</span></div></a>'
            for col, slug, n, nw in sorted(cols, key=lambda c: -c[2]))
        n_minis = len(hub_cat_urls[cat])
        blocks.append(
            f'<details class="cat"><summary><span class="cat-name">{esc(noun)}</span>'
            f'<span class="cat-meta">{len(cols)} faction{"s" if len(cols) != 1 else ""} · {n_minis:,} miniatures</span>'
            f'<span class="chev" aria-hidden="true">›</span></summary>'
            f'<div class="cols">{links}</div></details>')
    hub_desc = (f"Browse {total:,} 3D-printable STL miniatures from Kyoushuneko: Weird War and "
                "historical WW2 armies compatible with Bolt Action and Konflikt '47, and 32mm Fantasy "
                "wargaming armies. New army releases every month.")
    hub_body = f"""<h1>Kyoushuneko STL miniatures by faction</h1>
<p class="lead">{total:,} print-ready miniatures for tabletop wargaming: 28mm Weird War and historical WW2 forces
compatible with Bolt Action and Konflikt '47, and complete 32mm Fantasy armies, plus a back catalog of grimdark sci-fi.
A new, usable army release lands every month.</p>
<div class="cta"><a class="btn red" href="{PATREON}" rel="noopener">Join Patreon</a>
<a class="btn green" href="{MMF_TRIBES}" rel="noopener">Join MMF Tribes</a>
<a class="btn" href="/gallery/">Search the full gallery</a></div>
<div class="cats">{''.join(blocks)}</div>"""
    hub_ld = {"@context": "https://schema.org", "@type": "WebSite",
              "name": "Kyoushuneko Miniatures", "url": SITE_URL + "/",
              "publisher": {"@type": "Organization", "name": "Kyoushuneko Miniatures",
                            "url": MAIN_SITE, "logo": SITE_URL + "/icons/icon-512.png",
                            "sameAs": [PATREON, MMF_PROFILE]}}
    (out_dir / "index.html").write_text(
        page("Kyoushuneko Miniatures: Weird War, WW2 & Fantasy Army STL Miniatures",
             hub_desc, SITE_URL + "/factions/", hub_body, hub_ld), encoding="utf-8", newline="\n")

    product_pages = build_product_pages(
        products,
        ROOT,
        SITE_URL,
        descriptions_by_url=csv_descriptions,
        faction_meta=faction_meta,
        product_factions=product_factions,
        seo_overrides=seo_overrides["products"],
    )
    newest_all = max((p.get("published_at", "")[:10] for p in products), default="")

    urls = []
    active_routes = set()

    for route, seed_today in (("/", False), ("/gallery/", True), ("/factions/", False)):
        lm = resolve_page_lastmod(
            known_dates,
            route,
            page_file_for_route(ROOT, route),
            today,
            min_date=newest_all,
            prev_hash=prev_hashes.get(route, ""),
            seed_today_if_new=seed_today,
        )
        urls.append((SITE_URL + route, lm))
        active_routes.add(route)

    for route in STATIC_PAGES:
        file_path = page_file_for_route(ROOT, route)
        lm = (
            resolve_page_lastmod(known_dates, route, file_path, today)
            if file_path.is_file()
            else ""
        )
        urls.append((SITE_URL + route, lm))
        active_routes.add(route)

    for route, blog_lastmod in get_blog_sitemap_routes(ROOT):
        if route in active_routes:
            continue
        file_path = page_file_for_route(ROOT, route)
        lm = (
            resolve_page_lastmod(known_dates, route, file_path, today, min_date=blog_lastmod)
            if file_path.is_file()
            else blog_lastmod
        )
        urls.append((SITE_URL + route, lm))
        active_routes.add(route)

    for u, pub_date in pages:
        route = u[len(SITE_URL):]
        lm = resolve_page_lastmod(
            known_dates,
            route,
            page_file_for_route(ROOT, route),
            today,
            min_date=pub_date,
            prev_hash=prev_hashes.get(route, ""),
        )
        urls.append((u, lm))
        active_routes.add(route)

    for u, pub_date in product_pages:
        route = u[len(SITE_URL):]
        lm = resolve_page_lastmod(
            known_dates,
            route,
            page_file_for_route(ROOT, route),
            today,
            min_date=pub_date,
            prev_hash=prev_hashes.get(route, ""),
        )
        urls.append((u, lm))
        active_routes.add(route)

    for stale in [k for k in known_dates if k not in active_routes]:
        del known_dates[stale]
    save_page_dates(ROOT, known_dates)

    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, lm in urls:
        sm.append(f"  <url><loc>{esc(u)}</loc>" + (f"<lastmod>{lm}</lastmod>" if lm else "") + "</url>")
    sm.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sm) + "\n", encoding="utf-8", newline="\n")
    (ROOT / "robots.txt").write_text(
        f"User-agent: *\nDisallow: /scripts/\nDisallow: /gallery/?q=\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8", newline="\n")

    print(f"SEO pages: hub + {len(pages)} collection pages + {len(product_pages)} product pages, sitemap with {len(urls)} URLs")


if __name__ == "__main__":
    main()
