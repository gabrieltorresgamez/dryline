# Propose a loop or a correction

You know a road that belongs in Dryline, or something here is wrong? You need a free GitHub account and a browser, nothing else.

**Don't want to edit files?** [Open an issue](https://github.com/gabrieltorresgamez/dryline/issues/new/choose) and describe the loop or the mistake.

Everything you write on GitHub is public. Never use your home, a private route, or a recorded ride. Start the loop at a public place, such as a village.

## Propose a loop

**1. Collect the facts.**

- 3 to 20 places in riding order, one wherever the route could go another way. In a village, take the main road that you ride, not the centre. Dryline works out the roads between them, and closes the loop from the last place to the first.
- The coordinates of each place. Open [map.geo.admin.ch](https://map.geo.admin.ch) and zoom in until you see the road. Right-click on it, or press and hold on a phone. "WGS 84 (lat/lon)" shows the latitude first (about 46 to 48), then the longitude (about 6 to 10). "Elevation" is the height.
- At least one pass that the loop crosses. Its name in the file is the file name in [`content/passes`](content/passes) without `.toml`, such as `sattelegg`. If the pass is missing, [add it](#add-a-pass) in your copy before you send the proposal.

**2. Create the file.** Open [`content/loops`](content/loops) and choose "Add file", then "Create new file". GitHub makes your own copy of the project for you. Name the file after the loop, only with small letters, digits, and hyphens, such as `sattelegg-etzel.toml`. Write "ae" for "ä". Then fill in this example:

```toml
name = "Sattelegg and Etzel"
description = "From Einsiedeln over the Sattelegg (1190 m) to Siebnen, and back over the Etzel."
draft = true
passes = ["sattelegg", "etzel"]

[[waypoints]]
name = "Einsiedeln"
lon = 8.76502
lat = 47.1313

[[waypoints]]
name = "Sattelegg"
lon = 8.8469
lat = 47.1273

[[waypoints]]
name = "Siebnen"
lon = 8.8979
lat = 47.1762

[[waypoints]]
name = "Etzel"
lon = 8.7722
lat = 47.1734
```

- Give the pass itself a place too, with the coordinates from its file. Otherwise the route may go around it.
- Write the description in your own words. Heights are welcome, but only from the swisstopo map.
- Leave `draft = true`. The maintainer changes it once the loop is approved.

**3. Send it.** Choose "Commit changes", then "Propose changes". If you need a second file, such as a pass, add it now in your copy, to the same branch. Then choose "Create pull request". Say in it:

- why the loop is worth riding, and whether you rode it yourself and when
- which roads have a ban, a toll, or gravel, if you know of any
- where you have each fact from, for example "coordinates and heights from swisstopo"

**4. Wait for the checks.** For your first proposal, the maintainer has to start them. They calculate the route on a real map, and make sure that it comes within 300 m of each pass you named. If one fails, open "Details" and look for the line with your file name. It says what is wrong. Correct the file in your copy, and the checks run again.

Then the maintainer looks at the loop. It is only shown to riders once it is approved.

## Correct something

Open the file in [`content`](content), choose the pencil, and send the change like a new loop. Say what is wrong and how you know.

## Add a pass

Create a file in [`content/passes`](content/passes):

```toml
name = "Sattelegg"
lon = 8.8469
lat = 47.1273
```

Add it only if swisstopo lists it as a road pass, the point is on the road, and motorcycles may use that road. Say in the pull request how you know.

Add the pass at the end of [`frontend/src/passes.json`](frontend/src/passes.json) too, for the passport: `["sattelegg", "Sattelegg", 8.8469, 47.1273]`. Never move or remove a line there, because links to passports count the lines.

A pass can also have a status. The rules are in [content/README.md](content/README.md). It needs an official source that you read yourself. If you aren't sure, leave it out: Dryline then says "unknown".

## What you can't use

- Tracks, waypoint lists, or texts from other websites, apps, magazines, or books. Knowing a road from them is fine, copying isn't.
- Data from sites that require consent for reuse, such as alpen-paesse.ch, strassen.gr.ch, or ur.ch, not even a single pass status. Read the terms of the site first.

## Licence

By proposing a change, you agree that it is published under these licences:

- loops, passes, and descriptions: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Others may use and change them if they name the Dryline contributors and keep the licence.
- code: [AGPL-3.0](LICENSE)

## Check it on your computer

You don't have to, because GitHub checks every proposal. With Git, Python's [uv](https://docs.astral.sh/uv/), and Node.js 24:

```sh
make install
make check
```

To check the route on the map as well, build the map once with `make map`. It downloads about 500 MB. Then:

```sh
cd backend
uv run python -m dryline.content ../content --tiles ../data/map/tiles.tar
```

No output means that everything is fine. For changes to the code, read [AGENTS.md](AGENTS.md) and open an issue first.
