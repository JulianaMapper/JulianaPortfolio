"""Decorative-stitch guide tiles for bg_patterns' "stitch" pattern (2026-10-17).

Each tile is one seamless repeat, one letter per canvas cell (x right, y down). Letters are unit CLASSES, numbered in
SPATIAL order (A, B, C, D) so a short color list cycles sensibly: "colors": [c0, c1] gives A=c0, B=c1, C=c0, D=c1.
Stitches slant "/" and rows run top-left to bottom-right; "mirror": True flips left-right (reverse version).
The tiles come from debug/stitch_patterns/stitch_tiles_research.md: measured cell by cell off Stella James Creative's
printed 13-mesh stitch canvases, then re-verified 2026-10-17 (debug/stitch_patterns/verify_group1-3.md). "verified":
"reference" = matched an independent stitch reference (KC Needlepoint diagrams, Unwind Studio, Rittenhouse, Wikipedia...);
"card" = matched the stitch-guide card sold with the canvas (same maker, so not independent); "print" = the printed
canvas or a secondhand description only. nuts-about-needlepoint.com now serves spam: never cite it.
"approx" = the stitch has features one color per cell can't show (long/crossing/accent stitches).
"fold2" = how classes A, B, C... map onto a 2-color list when plain cycling would merge the wrong ones ("ABB": C takes B's
color; "ABM": C takes a 50/50 mix, so an accent stays visible and never chains the A units together).
Stitch-line printing (bg_patterns.stitch_segments): a stitch = a run along the class's slant inside one 4-connected unit.
"slant" = classes worked "\\" instead of "/" (or "|" = upright, "-" = horizontal); "maxlen" = cut longer runs (tents in frames, end-to-end ground stitches);
"kind": "cross" = an upright cross over 2 drawn as "+".
Checked 2026-10-17: every tile matches the research file, and every finite "/" run is a real stitch length for that stitch.
"uses" = what the stitch is recommended FOR, {use: "where it fits (source + URL)"}; stitches_for("water") lists them
(2026-11-09, Unwind Studio's "Best Needlepoint Stitches for Water" + other guides).
"""

STITCHES = {
    "diagonal_cashmere": dict(label="Diagonal Cashmere", verified="reference", approx=None, mini="good", tile="""
AABBB
AAABB
BAABB
BAAAB
BBAAB
BBAAA
BBBAA
ABBAA
ABBBA
AABBA"""),
    "diagonal_scotch": dict(label="Diagonal Scotch", verified="reference", approx=None, mini="good", tile="""
AABBBAAA
AABBBBBA
AAAABBBA
BAAABBBB
BAAAAABB
BBBAAABB
BBBAAAAA
BBBBBAAA"""),
    "corduroy": dict(label="Corduroy Variation", verified="reference", mini="good", approx=None,
        note="vertical rows: a satin ribbon over 2 (A, 2 columns wide) then a tent column (B)", tile="""
AAB"""),
    "diagonal_milanese": dict(label="Diagonal Milanese", verified="reference", approx=None, mini="good", tile="""
BAAABBBBBBAAAAAABBBA
BAAAAAABBBABAAABBBBB
BABAAABBBBBBAAAAAABB
BBBAAAAAABBBABAAABBB
BBBABAAABBBBBBAAAAAA
BBBBBAAAAAABBBABAAAB
AABBBABAAABBBBBBAAAA
ABBBBBBAAAAAABBBABAA
AAAABBBABAAABBBBBBAA
AAABBBBBBAAAAAABBBAB
AAAAAABBBABAAABBBBBB
ABAAABBBBBBAAAAAABBB
BBAAAAAABBBABAAABBBB
BBABAAABBBBBBAAAAAAB
BBBBAAAAAABBBABAAABB
ABBBABAAABBBBBBAAAAA
BBBBBBAAAAAABBBABAAA
AAABBBABAAABBBBBBAAA
AABBBBBBAAAAAABBBABA
AAAAABBBABAAABBBBBBA"""),
    "woven_trellis": dict(label="Woven Trellis", verified="reference", mini="good", slant={"B": "\\"},
        approx="each group = 3 stitches over 3, 2, 3; A groups slant /, B groups slant \\ (mirror); the print shows which cells, not the slant", tile="""
AAAB
AABA
ABBB
BABB"""),
    "cushion": dict(label="Cushion (framed Scotch)", verified="reference", approx=None, mini="good", maxlen={"B": 1},
        note="\"Cushion\" more often just means plain Scotch; this is Scotch boxes in tent frames", tile="""
BBBB
BAAA
BAAA
BAAA"""),
    "souffle": dict(label="Soufflé", verified="reference", mini="good", maxlen={"C": 1},
        approx="C = accent: two tent stitches stacked vertically", fold2="ABM", tile="""
BBBBAAAAAB
CBBBBCAAAA
CBBBBCAAAA
AABBBBBAAA
AAACBBBBCA
AAACBBBBCA
AAAAABBBBB
BCAAAACBBB
BCAAAACBBB
BBBAAAAABB
BBBBCAAAAC
BBBBCAAAAC
ABBBBBAAAA
AACBBBBCAA
AACBBBBCAA
AAAABBBBBA
CAAAACBBBB
CAAAACBBBB
BBAAAAABBB
BBBCAAAACB
BBBCAAAACB
BBBBBAAAAA
ACBBBBCAAA
ACBBBBCAAA
AAABBBBBAA
AAAACBBBBC
AAAACBBBBC
BAAAAABBBB
BBCAAAACBB
BBCAAAACBB"""),
    # A = background chains, B and C = the two accent chains; with 2 colors both accents share the second color
    "byzantine_scotch": dict(label="Byzantine Scotch", verified="card", approx=None, maxlen={"A": 3},
        note="A = ground of stitches over 3; B and C = Scotch accent boxes", mini="OK", fold2="ABB", tile="""
CCCAAAAAABBBAAAAAA
CCCAAAAAABBBAAAAAA
CCCAAAAAABBBAAAAAA
AAACCCAAAAAABBBAAA
AAACCCAAAAAABBBAAA
AAACCCAAAAAABBBAAA
AAAAAACCCAAAAAABBB
AAAAAACCCAAAAAABBB
AAAAAACCCAAAAAABBB
BBBAAAAAACCCAAAAAA
BBBAAAAAACCCAAAAAA
BBBAAAAAACCCAAAAAA
AAABBBAAAAAACCCAAA
AAABBBAAAAAACCCAAA
AAABBBAAAAAACCCAAA
AAAAAABBBAAAAAACCC
AAAAAABBBAAAAAACCC
AAAAAABBBAAAAAACCC"""),
    "double_scotch": dict(label="Double Scotch with Accents", verified="card", mini="OK", slant={"B": "\\"},
        approx="A units slant /, B units slant \\ (mirror images); C = accent: a small mosaic (over 1, 2, 1)", fold2="ABM", tile="""
BBBAAAAB
BBBCCBBB
BBBCCBBB
BAAAABBB
BAAAABBB
CAAAAAAC
CAAAAAAC
BBBAAAAB"""),
    # A = tent rows, B and C = Diagonal Scotch rows; with 2 colors both Scotch rows share the second color
    "moorish": dict(label="Moorish", verified="reference", approx=None, mini="good", maxlen={"A": 1}, fold2="ABB", tile="""
CCCAAABBBAAA
CCCCCABBBBBA
AACCCAAABBBA
BACCCCCABBBB
BAAACCCAAABB
BBBACCCCCABB
BBBAAACCCAAA
BBBBBACCCCCA
AABBBAAACCCA
CABBBBBACCCC
CAAABBBAAACC
CCCABBBBBACC"""),
    "scotch": dict(label="Scotch (checkered)", verified="reference", approx=None, mini="good", tile="""
AAABBB
AAABBB
AAABBB
BBBAAA
BBBAAA
BBBAAA"""),
    "mosaic": dict(label="Mosaic", verified="reference", approx=None, mini="good", tile="""
AABB
AABB
BBAA
BBAA"""),
    "diagonal_mosaic": dict(label="Diagonal Mosaic (= Condensed Mosaic)", verified="reference", approx=None, mini="good", tile="""
AAABBB
BAAABB
BBAAAB
BBBAAA
ABBBAA
AABBBA"""),
    # Byzantine comes in several sizes (verify_group2.md): the default is KC's over 2 (3 stitches per step, smallest);
    # the classic textbook one is over 4 (4 per step); Stella's print is over 3 with 5 per step ("Byzantine #3").
    "byzantine": dict(uses={'water': "'skies, water, and big backgrounds' (Stitchmate, https://stitchmate.app/guides/needlepoint-background-stitches)"}, label="Byzantine (over 2)", verified="reference", approx=None, mini="good", tile="""
AAAABBBB
BBAAAABB
BBAAAABB
BBBBAAAA
BBBBAAAA
AABBBBAA
AABBBBAA
AAAABBBB"""),
    "byzantine_wide": dict(label="Wide Byzantine (over 3, 4 per step)", verified="print", approx=None, mini="OK",
        note="from a secondhand description of Janet Perry's \"Wide Byzantine\"", tile="""
AAAAAABBBBBB
BBBAAAAAABBB
BBBAAAAAABBB
BBBAAAAAABBB
BBBBBBAAAAAA
BBBBBBAAAAAA
BBBBBBAAAAAA
AAABBBBBBAAA
AAABBBBBBAAA
AAABBBBBBAAA
AAAAAABBBBBB
AAAAAABBBBBB"""),
    "byzantine_classic": dict(label="Byzantine, classic (over 4, 4 per step)", verified="reference", approx=None,
        mini="too big (only just reads at 25)", note="3 bands per repeat; 2 colors would need a 48x48 repeat", tile="""
AAAAAAAAAABBBBBBBCCCCCCC
CCCAAAAAAABBBBBBBCCCCCCC
CCCAAAAAAABBBBBBBBBBCCCC
CCCAAAAAAAAAABBBBBBBCCCC
CCCCCCAAAAAAABBBBBBBCCCC
CCCCCCAAAAAAABBBBBBBBBBC
CCCCCCAAAAAAAAAABBBBBBBC
CCCCCCCCCAAAAAAABBBBBBBC
BBCCCCCCCAAAAAAABBBBBBBB
BBCCCCCCCAAAAAAAAAABBBBB
BBCCCCCCCCCCAAAAAAABBBBB
BBBBBCCCCCCCAAAAAAABBBBB
BBBBBCCCCCCCAAAAAAAAAABB
BBBBBCCCCCCCCCCAAAAAAABB
BBBBBBBBCCCCCCCAAAAAAABB
ABBBBBBBCCCCCCCAAAAAAAAA
ABBBBBBBCCCCCCCCCCAAAAAA
ABBBBBBBBBBCCCCCCCAAAAAA
AAAABBBBBBBCCCCCCCAAAAAA
AAAABBBBBBBCCCCCCCCCCAAA
AAAABBBBBBBBBBCCCCCCCAAA
AAAAAAABBBBBBBCCCCCCCAAA
AAAAAAABBBBBBBCCCCCCCCCC
AAAAAAABBBBBBBBBBCCCCCCC"""),
    # band order across the stair is A B C D (the research file's D and C swapped), so 2 colors alternate bands
    "byzantine_3": dict(label="Byzantine #3 (over 3, 5 per step)", verified="print", approx=None,
        mini="too big (4 colors); OK with 2", note="the layout on Stella James Creative's Byzantine canvas", tile="""
AAABBBCCCCCCCDDDDDDDAAAA
AAABBBBBBBCCCDDDDDDDAAAA
AAABBBBBBBCCCCCCCDDDAAAA
AAABBBBBBBCCCCCCCDDDDDDD
AAAAAAABBBCCCCCCCDDDDDDD
AAAAAAABBBBBBBCCCDDDDDDD
AAAAAAABBBBBBBCCCCCCCDDD
DDDDAAABBBBBBBCCCCCCCDDD
DDDDAAAAAAABBBCCCCCCCDDD
DDDDAAAAAAABBBBBBBCCCDDD
CDDDAAAAAAABBBBBBBCCCCCC
CDDDDDDDAAABBBBBBBCCCCCC
CDDDDDDDAAAAAAABBBCCCCCC
CDDDDDDDAAAAAAABBBBBBBCC
CCCCCDDDAAAAAAABBBBBBBCC
CCCCCDDDDDDDAAABBBBBBBCC
CCCCCDDDDDDDAAAAAAABBBCC
BBCCCDDDDDDDAAAAAAABBBBB
BBCCCCCCCDDDAAAAAAABBBBB
BBCCCCCCCDDDDDDDAAABBBBB
BBCCCCCCCDDDDDDDAAAAAAAB
BBBBBBCCCDDDDDDDAAAAAAAB
BBBBBBCCCCCCCDDDAAAAAAAB
BBBBBBCCCCCCCDDDDDDDAAAB"""),
    # From the maker's own diagrams (2026-10-17), checked cell by cell:
    # Serendipity Needleworks' Byzantine: over 2, 4 stitches per step (the corner stitch shared), steps of 3.
    "byzantine_4step": dict(label="Byzantine (over 2, 4 per step)", verified="reference", approx=None, mini="good",
        note="Serendipity Needleworks' diagram; our default 'byzantine' is KC's 3 per step", tile="""
AAAAABBBBBAABBBBBAAAAABB
BBBAABBBBBAAAAABBAAAAABB
BBBAAAAABBAAAAABBBBBAABB
ABBAAAAABBBBBAABBBBBAAAA
ABBBBBAABBBBBAAAAABBAAAA
ABBBBBAAAAABBAAAAABBBBBA
AAAABBAAAAABBBBBAABBBBBA
AAAABBBBBAABBBBBAAAAABBA
BBAABBBBBAAAAABBAAAAABBB
BBAAAAABBAAAAABBBBBAABBB
BBAAAAABBBBBAABBBBBAAAAA
BBBBBAABBBBBAAAAABBAAAAA
BBBBBAAAAABBAAAAABBBBBAA
AAABBAAAAABBBBBAABBBBBAA
AAABBBBBAABBBBBAAAAABBAA
BAABBBBBAAAAABBAAAAABBBB
BAAAAABBAAAAABBBBBAABBBB
BAAAAABBBBBAABBBBBAAAAAB
BBBBAABBBBBAAAAABBAAAAAB
BBBBAAAAABBAAAAABBBBBAAB
AABBAAAAABBBBBAABBBBBAAA
AABBBBBAABBBBBAAAAABBAAA
AABBBBBAAAAABBAAAAABBBBB
AAAAABBAAAAABBBBBAABBBBB"""),
    # Byzantine Scotch with a classic over-4 Byzantine ground: Scotch boxes on the lattice (3,3), (10,-1); the ground
    # runs are 4 or 8 (two over-4 stitches end to end, cut by maxlen).
    "byzantine_scotch_classic": dict(label="Byzantine Scotch, classic (over-4 ground)", verified="reference",
        approx=None, mini="OK", maxlen={"A": 4}, note="A = over-4 ground steps, B = Scotch boxes (the maker's diagram)", tile="""
BBBAAAAAAABBBAAAAAAABBBAAAAAAAAAA
BBBAAAAAAABBBAAAAAAAAAABBBAAAAAAA
BBBAAAAAAAAAABBBAAAAAAABBBAAAAAAA
AAABBBAAAAAAABBBAAAAAAABBBAAAAAAA
AAABBBAAAAAAABBBAAAAAAAAAABBBAAAA
AAABBBAAAAAAAAAABBBAAAAAAABBBAAAA
AAAAAABBBAAAAAAABBBAAAAAAABBBAAAA
AAAAAABBBAAAAAAABBBAAAAAAAAAABBBA
AAAAAABBBAAAAAAAAAABBBAAAAAAABBBA
AAAAAAAAABBBAAAAAAABBBAAAAAAABBBA
BBAAAAAAABBBAAAAAAABBBAAAAAAAAAAB
BBAAAAAAABBBAAAAAAAAAABBBAAAAAAAB
BBAAAAAAAAAABBBAAAAAAABBBAAAAAAAB
AABBBAAAAAAABBBAAAAAAABBBAAAAAAAA
AABBBAAAAAAABBBAAAAAAAAAABBBAAAAA
AABBBAAAAAAAAAABBBAAAAAAABBBAAAAA
AAAAABBBAAAAAAABBBAAAAAAABBBAAAAA
AAAAABBBAAAAAAABBBAAAAAAAAAABBBAA
AAAAABBBAAAAAAAAAABBBAAAAAAABBBAA
AAAAAAAABBBAAAAAAABBBAAAAAAABBBAA
BAAAAAAABBBAAAAAAABBBAAAAAAAAAABB
BAAAAAAABBBAAAAAAAAAABBBAAAAAAABB
BAAAAAAAAAABBBAAAAAAABBBAAAAAAABB
ABBBAAAAAAABBBAAAAAAABBBAAAAAAAAA
ABBBAAAAAAABBBAAAAAAAAAABBBAAAAAA
ABBBAAAAAAAAAABBBAAAAAAABBBAAAAAA
AAAABBBAAAAAAABBBAAAAAAABBBAAAAAA
AAAABBBAAAAAAABBBAAAAAAAAAABBBAAA
AAAABBBAAAAAAAAAABBBAAAAAAABBBAAA
AAAAAAABBBAAAAAAABBBAAAAAAABBBAAA
AAAAAAABBBAAAAAAABBBAAAAAAAAAABBB
AAAAAAABBBAAAAAAAAAABBBAAAAAAABBB
AAAAAAAAAABBBAAAAAAABBBAAAAAAABBB"""),
    # Hungarian: UPRIGHT stitches (slant "|"), units of 3 over 2, 4, 2; neighbors share the short columns and sit a
    # half-drop apart. 4 classes so vertically stacked units differ (2 colors cycle A, B, A, B).
    "hungarian": dict(uses={'water': 'rivers and lakes; turn it sideways for calm water (Serendipity Needleworks, https://www.serendipityneedleworks.com/needlepoint-stitch-rivers-lakes/); see horizontal_hungarian'}, label="Hungarian (upright 2, 4, 2)", verified="reference", approx=None, mini="good",
        slant={"A": "|", "B": "|", "C": "|", "D": "|"}, note="upright stitches: printed between the canvas threads", tile="""
DADD
AAAD
AAAB
BABB
BCBB
CCCB
CCCD
DCDD"""),
    # Double Brick (the maker's diagram): PAIRS of upright stitches over 4, each pair dropped 2 from its neighbors.
    "double_brick": dict(uses={'water': 'wave caps on water (KC Needlepoint uses the over-2 size, https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water); see double_brick_2'}, label="Double Brick (upright pairs over 4)", verified="reference", approx=None, mini="good",
        slant={"A": "|", "B": "|", "C": "|", "D": "|"}, note="upright stitches: printed between the canvas threads", tile="""
AADD
AADD
AABB
AABB
CCBB
CCBB
CCDD
CCDD"""),
    # Wicker (the maker's diagram): a checkerboard of 3x3 blocks, 3 upright stitches over 3 (A) alternating with
    # 3 horizontal stitches over 3 (B), like a woven basket.
    "wicker": dict(label="Wicker (3 upright / 3 horizontal blocks)", verified="reference", approx=None, mini="good",
        slant={"A": "|", "B": "-"}, note="straight stitches: printed between the canvas threads", tile="""
AAABBB
AAABBB
AAABBB
BBBAAA
BBBAAA
BBBAAA"""),
    # Brick (upright over 2) (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/brick-stitch-vertical-single; https://morganjuliadesigns.com/blogs/needlepoint-notes/stitch-of-the-month-brick-stitch
    "brick": dict(uses={"water": "harbors, structured waves, water meeting docks or boats; two shades of one color for tonal shifts (Unwind Studio, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water)"}, label="Brick (upright over 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|", "C": "|", "D": "|"}, note="Upright stitches over 2, every other column dropped by 1 (half a stitch). Tile 2x4, 4 classes. Reads from ~6x6.", tile="""
AD
AC
BC
BD"""),
    # Parisian (batch 2, 2026-10-17). Sources: https://en.wikipedia.org/wiki/Parisian_stitch; https://www.unwind.studio/blogs/needlepoint-stitches/parisian-stitch
    "parisian": dict(uses={'water': "windy lakes, angled reflections, rivers (Unwind Studio's Chama River guide uses it for water, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water)"}, label="Parisian", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, note="Upright over 3 (A) alternating with upright over 1 (B) across the row; next row puts the long stitch under the short one. Tile 2x4. Reads from ~8x8 stitches; B runs are single cells (short ticks).", tile="""
AB
AA
AA
BA"""),
    # Hungarian Ground (batch 2, 2026-10-17). Sources: https://rsnstitchbank.org/stitch/hungarian-grounding-stitch; https://www.unwind.studio/blogs/needlepoint-stitches/hungarian-grounding-stitch; https://www.serendipityneedleworks.com/all-about-the-double-hungarian-ground-stitch/
    "hungarian_ground": dict(label="Hungarian Ground", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|", "C": "|"}, maxlen={"B": 2}, note="Florentine zigzag (A,C bands, upright over 4, step 1, period 4 columns) alternating with Hungarian diamonds (B: 4 stitches over 2 = columns 2-4-2 with the middle column as two stacked 2s, hence maxlen 2). Tile 4 wide x 12 tall. Diamonds sit under each zigzag peak. Unwind Studio version uses 5-thread", tile="""
AAAA
AAAA
AABA
ABBB
CBBB
CCBC
CCCC
CCCC
BCCC
BBCB
BBAB
BAAA"""),
    # Upright Gobelin (straight, over 2) (batch 2, 2026-10-17). Sources: https://www.needlework-tips-and-techniques.com/gobelin-stitch.html; https://www.serendipityneedleworks.com/?p=8254
    "upright_gobelin": dict(label="Upright Gobelin (straight, over 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, note="Straight Gobelin = upright stitches in aligned rows, over N threads (2 here; the straight/upright Gobelin is the same stitch, N is the only variable; use 4 for the Bargello unit). Rows alternate A/B so each row prints as a band. Tile 2x4.", tile="""
AA
AA
BB
BB"""),
    # Bargello flame (over 4, step 2) (batch 2, 2026-10-17). Sources: https://en.wikipedia.org/wiki/Bargello_(needlework); https://rsnstitchbank.org/stitch/hungarian-grounding-stitch
    "bargello_flame": dict(uses={'water': "'Bargello stitches for water'; vertical reads choppy (KC Needlepoint, https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water)"}, label="Bargello flame (over 4, step 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, note="Upright over 4, each stitch offset 2 from the last (up 3 steps, down 3 steps; zigzag period 6 columns); successive lines stack, alternating A/B. Tile 6x8. Needs about 12 columns (2 repeats) x 12 rows to read as flame; fits 25-50 stitch pieces well (4-8 peaks).", tile="""
ABBABB
ABBABB
AABBBA
AABBBA
BAABAA
BAABAA
BBAAAB
BBAAAB"""),
    # Smyrna Cross (over 2) (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/smyrna-cross-stitch; https://en.wikipedia.org/wiki/Smyrna_stitch; https://pieceworkmagazine.com/a-stitch-in-time-smyrna-cross-stitch/
    "smyrna_2": dict(label="Smyrna Cross (over 2)", verified="reference", approx=None, mini="good", kind={"A": "smyrna", "B": "smyrna"}, note="reference (unit); tiling inferred. NEW kind 'smyrna' (X + upright cross) over a 2x2 unit. Checkerboard of 2x2 blocks so no two same-class units share an edge. Units share boundary holes. Needs implementation; checker cannot draw it.", tile="""
AABB
AABB
BBAA
BBAA"""),
    # Smyrna Cross (over 4) (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/smyrna-cross-stitch; https://en.wikipedia.org/wiki/Smyrna_stitch; https://pieceworkmagazine.com/a-stitch-in-time-smyrna-cross-stitch/
    "smyrna_4": dict(label="Smyrna Cross (over 4)", verified="reference", approx=None, mini="good", kind={"A": "smyrna", "B": "smyrna"}, note="reference (unit); tiling inferred. NEW kind 'smyrna' over a 4x4 unit (the traditional size). The existing 'cross' kind hard-codes 0.9 pitch arms, so it only fits 2x2; smyrna must scale arms to the unit.", tile="""
AAAABBBB
AAAABBBB
AAAABBBB
AAAABBBB
BBBBAAAA
BBBBAAAA
BBBBAAAA
BBBBAAAA"""),
    # Rice Stitch (over 4, ties over 2) (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/rice-stitch; https://www.kcneedlepoint.com/blogs/news/a-stitch-we-use-over-and-over-again-rice-stitch; https://www.serendipityneedleworks.com/all-about-rice-stitch-2
    "rice_4": dict(label="Rice Stitch (over 4, ties over 2)", verified="reference", approx=None, mini="good", kind={"A": "rice", "B": "rice"}, note="reference (unit, KC diagram measured); tiling from KC diagram. NEW kind 'rice': X over 4x4 + 4 ties (each over 2) forming a diamond through the 4 edge-midpoint holes. KC diagram: units 4 pitches apart in a row = adjacent units share boundary holes.", tile="""
AAAABBBB
AAAABBBB
AAAABBBB
AAAABBBB
BBBBAAAA
BBBBAAAA
BBBBAAAA
BBBBAAAA"""),
    # Algerian Eye (over 2, 8 spokes) (batch 2, 2026-10-17). Sources: https://trc-leiden.nl/trc-needles/techniques/embroidery/embroidery-stitches/algerian-eyelet; https://pieceworkmagazine.com/a-stitch-in-time-algerian-eye-and-eyelet-stitch/; https://www.serendipityneedleworks.com/?p=10669
    "algerian_eye_2": dict(label="Algerian Eye (over 2, 8 spokes)", verified="reference", approx=None, mini="good", kind={"A": "eyelet", "B": "eyelet"}, note="reference (unit size 'even number of threads'); tiling inferred. NEW kind 'eyelet' (8 spokes) over 2x2: each spoke is one hole step. Smallest legal size; mostly a dotted star.", tile="""
AABB
AABB
BBAA
BBAA"""),
    # Algerian Eye (over 4, 8 spokes) (batch 2, 2026-10-17). Sources: https://trc-leiden.nl/trc-needles/techniques/embroidery/embroidery-stitches/algerian-eyelet; https://pieceworkmagazine.com/a-stitch-in-time-algerian-eye-and-eyelet-stitch/; https://www.serendipityneedleworks.com/?p=10669
    "algerian_eye_4": dict(label="Algerian Eye (over 4, 8 spokes)", verified="reference", approx=None, mini="good", kind={"A": "eyelet", "B": "eyelet"}, note="reference (unit); tiling inferred. NEW kind 'eyelet' (8 spokes; kp.spokes=16 for the 16-stitch variant) over 4x4. Standard size ('over four threads').", tile="""
AAAABBBB
AAAABBBB
AAAABBBB
AAAABBBB
BBBBAAAA
BBBBAAAA
BBBBAAAA
BBBBAAAA"""),
    # Upright Cross (over 2, offset rows) (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/upright-cross-stitch; https://pieceworkmagazine.com/a-stitch-in-time-the-upright-cross-stitch/
    "upright_cross": dict(label="Upright Cross (over 2, offset rows)", verified="reference", approx="half the density of the true staggered upright cross (one + per 4 cells, not per 2)", mini="good", kind={"A": "cross", "B": "cross", "C": "cross", "D": "cross"}, note="reference (unit); tile is an approximation of KC's stagger. Uses ONLY the existing 'cross' kind (one + per 2x2 unit). KC's true lattice (plus centers every 2 columns, rows 1 apart and shifted 1) has 1 plus per 2 cells, which a unit-per-cell tile cannot hold (2x2 blocks would overlap). This tile = 2x", tile="""
AABB
AABB
DCCD
DCCD"""),
    # Alternating French Knots and Tent (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/alternating-french-knots-and-tent-stitch
    "french_knot_alt": dict(uses={"water": "foam: shorelines, white-water rapids, waterfall bases, splashes; works over other stitches (Unwind Studio, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water)"}, label="Alternating French Knots and Tent", verified="reference", approx="marks knot positions only (not wraps or size)", mini="good", slant={"A": "/", "B": "/"}, maxlen={"A": 1, "B": 1}, kind={"A": "knot"}, note="reference (KC diagram measured). NEW kind 'knot' (filled dot on each cell of the class). Checkerboard of single-cell knots (A) and tents (B, '/' maxlen 1) measured off KC's diagram: knots on cells with col+row odd, tents on col+row even.", tile="""
AB
BA"""),
    # French Knots scattered on Tent ground (quincunx) (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/alternating-french-knots-and-tent-stitch
    "french_knot_scatter": dict(uses={"water": "foam: shorelines, white-water rapids, waterfall bases, splashes; works over other stitches (Unwind Studio, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water)"}, label="French Knots scattered on Tent ground (quincunx)", verified="print", approx="knot spacing is our own design (no published rule); marks knot positions only", mini="good", slant={"A": "/", "B": "/"}, maxlen={"A": 1, "B": 1}, kind={"A": "knot"}, note="design option (no published spacing rule). NEW kind 'knot'. Knots where (x + 2y) mod 5 == 0 (knight-move quincunx, 1 knot per 5 cells) on a tent ground (B, '/' maxlen 1). The spacing is OUR design choice; no source gives a rule.", tile="""
ABBBB
BBBAB
BABBB
BBBBA
BBABB"""),
    # Jacquard (batch 2, 2026-10-17). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/jacquard-stitch; https://rsnstitchbank.org/stitch/jacquard-stitch; https://stitchmate.app/guides/byzantine-stitch-needlepoint
    "jacquard": dict(label="Jacquard", verified="reference", approx=None, mini="good", slant={"B": "/"}, maxlen={"A": 1}, note="A = tent-stitch staircase, B = Byzantine (over 2) staircase, 4 stitches per step.", tile="""
BBBBBA
AAABBA
BBABBB
BBABBB
BBAAAA
BBBBBA"""),
    # Reversed Mosaic (batch 2, 2026-10-17). Sources: https://en.wikipedia.org/wiki/Mosaic_stitch; https://www.serendipityneedleworks.com/reversed-mosaic-stitch/; https://trc-leiden.nl/trc-needles/techniques/embroidery/embroidery-stitches/reversed-mosaic-stitch
    "reversed_mosaic": dict(label="Reversed Mosaic", verified="reference", approx=None, mini="good", slant={"B": "\\"}, note="2x2-cell Mosaic units (short, long, short) in a checkerboard; A units slant /, B units slant \\ . Needs per-class slant.", tile="""
AABB
AABB
BBAA
BBAA"""),
    # Alternating Scotch (Scotch checker, reversed) (batch 2, 2026-10-17). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/scotch-stitch-plus-reversed-scotch-stitch; https://stitchmate.app/guides/scotch-stitch-needlepoint
    "alternating_scotch": dict(label="Alternating Scotch (Scotch checker, reversed)", verified="reference", approx=None, mini="good", slant={"B": "\\"}, note="3x3 Scotch boxes (1,2,3,2,1), checkerboard; A boxes slant /, B boxes slant \\ .", tile="""
AAABBB
AAABBB
AAABBB
BBBAAA
BBBAAA
BBBAAA"""),
    # Nobuko (batch 2, 2026-10-17). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/nobuko-stitch; https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-nobuko-stitch; https://stitchmate.app/guides/needlepoint-background-stitches
    "nobuko": dict(uses={"water": "choppy water, gentle coastal waves, reflections of trees or buildings in ponds (Unwind Studio, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water); streams (Serendipity Needleworks, https://www.serendipityneedleworks.com/water-features/); ripples on water (Stitchmate, https://stitchmate.app/guides/needlepoint-background-stitches)"}, label="Nobuko", verified="reference", approx=None, mini="good", note="short (over 1) and long (over 3) stitch alternate along a horizontal row; next row nests two holes lower. 2 classes = alternate bands.", tile="""
AA
AB
BB
AB"""),
    # Oriental (batch 2, 2026-10-17). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/oriental-stitch; http://rittenhouseneedlepoint.blogspot.com/2009/06/stitch-of-week-oriental.html
    "oriental": dict(label="Oriental", verified="reference", approx=None, mini="good", fold2="ABB", note="A = first Milanese triangle row (1,2,3,4); B = reversed triangle row (4,3,2,1); C = the three over-2 filler stitches between the rows (separate class because merged with B the over-4 stitches and fillers would chain into runs of 5). 2-color: fold2 ABB (C takes B's color) or C=c0 under plain cycling.", tile="""
AAAACCCBBBABAAACCCBBBBBBAA
AAACCCBBBBBBAAAAAACCCBBBAB
AAAAAACCCBBBABAAACCCBBBBBB
ABAAACCCBBBBBBAAAAAACCCBBB
BBAAAAAACCCBBBABAAACCCBBBB
BBABAAACCCBBBBBBAAAAAACCCB
BBBBAAAAAACCCBBBABAAACCCBB
CBBBABAAACCCBBBBBBAAAAAACC
BBBBBBAAAAAACCCBBBABAAACCC
CCCBBBABAAACCCBBBBBBAAAAAA
CCBBBBBBAAAAAACCCBBBABAAAC
AACCCBBBABAAACCCBBBBBBAAAA
ACCCBBBBBBAAAAAACCCBBBABAA"""),
    # Cashmere (classic grid of 2x3 blocks) (batch 2, 2026-10-17). Sources: https://rsnstitchbank.org/stitch/cashmere-stitch; https://stitchmate.app/guides/cashmere-stitch-needlepoint; https://www.kcneedlepoint.com/blogs/stitch-vault/cashmere-stitch
    "cashmere": dict(label="Cashmere (classic grid of 2x3 blocks)", verified="reference", approx=None, mini="good", note="upright 2-wide x 3-high blocks of 1,2,2,1 in a straight (unstaggered) grid; A/B alternate in both directions so same-class blocks only meet at corners.", tile="""
AABB
AABB
AABB
BBAA
BBAA
BBAA"""),
    # Bargello hearts (2026-11-09, the maker: "do we have the bargello heart"). Measured off the diagrams pixel by pixel,
    # one grid square = one canvas thread; every column's runs checked (wrap joined) against the stitch lengths below.
    # Reverse Heart Bargello: https://morganjuliadesigns.com/blogs/needlepoint-notes/stitch-of-the-month-reverse-heart-bargello
    "bargello_heart": dict(label="Reverse Heart Bargello (over 1, 3, 5)", verified="reference", approx=None, mini="OK",
        slant={"A": "|", "B": "|", "C": "|", "D": "|"}, uses={"hearts": "all-over rows of upright hearts alternating with upside-down hearts, no bare canvas (Morgan Julia Designs)"},
        note="Upright stitches over 1, 3 and 5, step 1. A zigzag line (period 4) and a V line (period 8) alternate down the canvas; each heart = zigzag above + V below (7 wide x 7 tall, lobes at +/-2, neighbors joined by a shared over-1). Bands A B C D; repeat 8 x 32. Checked against MJD's 80-column chart and its one-heart close-up.", tile="""
DDDADDDA
ADAAADAA
AAAAAAAA
AAAAABAA
AAAABBBA
AAABBBBB
BABBBBBB
BBBBBBBB
BCBBBCBB
CCCBCCCB
CCCCCCCC
CCCCCCCD
DCCCCCDD
DDCCCDDD
DDDCDDDD
DDDDDDDD
DDDADDDA
ADAAADAA
AAAAAAAA
ABAAAAAA
BBBAAAAA
BBBBAAAB
BBBBBABB
BBBBBBBB
BCBBBCBB
CCCBCCCB
CCCCCCCC
CCCDCCCC
CCDDDCCC
CDDDDDCC
DDDDDDDC
DDDDDDDD"""),
    # Heart Bargello (interlocking): https://cocofrankstudio.com/blogs/blog/heart-bargello-stitch ; same heart profile as
    # Greystone's small Bargello heart (https://www.greystoneneedlepoint.com/blogs/news/bargello-heart-stitch)
    "bargello_heart_interlocking": dict(label="Heart Bargello, interlocking (over 3, 5, 6)", verified="reference", approx=None, mini="OK",
        slant={"A": "|", "B": "|", "C": "|"}, maxlen={"D": 1},
        uses={"hearts": "all-over interlocking hearts; the little gap where hearts meet takes a tent or a sparkle thread (Coco Frank Studio)"},
        note="Upright hearts 7 wide: lengths 3,5,6,6,6,5,3, flat two-column lobes, V point. Side-by-side hearts share an edge column, dropped 3; the upper heart's tip sits in the lower heart's cleft. Each heart touches six others, so it needs 3 colors (A, B, C). D = the one-hole gap Coco leaves bare or fills with sparkle: drawn as a tent. Repeat 12 x 18.", tile="""
CAABAACCCCCC
AAAAAAACCCCC
AAAAAAADCCCD
AAAAAAABBCBB
BAAAAABBBBBB
BDAAADBBBBBB
BCCACCBBBBBB
CCCCCCCBBBBB
CCCCCCCDBBBD
CCCCCCCAABAA
ACCCCCAAAAAA
ADCCCDAAAAAA
ABBCBBAAAAAA
BBBBBBBAAAAA
BBBBBBBDAAAD
BBBBBBBCCACC
CBBBBBCCCCCC
CDBBBDCCCCCC"""),
    # Diagonal Triple Parisian (water batch, 2026-11-09). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/diagonal-triple-parisian-stitch; https://www.kcneedlepoint.com/blogs/stitch-vault/diagonal-triple-parisian-stitch
    "diagonal_triple_parisian": dict(label="Diagonal Triple Parisian", verified="reference", approx=None, mini="good", fold2="ABB", uses={'water': 'water, skies, large areas (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/diagonal-triple-parisian-stitch)'}, note='Along each diagonal: 3 stitches over 4 (A/B) alternate with 3 over 2 (C), shorts centered on the longs; the next row sets long against short. Repeat 6 x 6.', tile="""
AABBBA
ACCCAA
CCCAAA
BBAAAB
BCCCBB
CCCBBB"""),
    # Bargello Wave (upright over 3, rounded) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/bargello-wave-vertical; https://www.unwind.studio/blogs/needlepoint-stitches/bargello-wave
    "bargello_wave": dict(label="Bargello Wave (upright over 3, rounded)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={'water': "open sea, stylized waves, water borders (Unwind Studio, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water); 'great stitches for water' (KC Needlepoint, https://www.kcneedlepoint.com/blogs/stitch-vault/bargello-wave-vertical)"}, note="Upright over 3, step 1, with PAIRS at crest and trough so the peaks round off (column profile 0,0,1,2,2,1, repeat 6). KC's diagram leaves one open thread between rows; KC says rows can also touch, which is what this tile does. Unwind's text reads as over 4.", tile="""
AABBBB
AAABBA
AAAAAA
BBAAAA
BBBAAB
BBBBBB"""),
    # Bargello Wave, horizontal (over 3) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/bargello-stitch-horizontal
    "bargello_wave_horizontal": dict(label="Bargello Wave, horizontal (over 3)", verified="reference", approx=None, mini="good", slant={"A": "-", "B": "-"}, uses={'water': 'water and sky; worked horizontally it reads calmer (KC Needlepoint, https://www.kcneedlepoint.com/blogs/stitch-vault/bargello-stitch-horizontal; https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water)'}, note="The rounded Bargello wave turned on its side: horizontal stitches over 3, rows touching. KC's own horizontal diagram leaves an open thread between rows.", tile="""
AAABBB
AAABBB
BAAABB
BBAAAB
BBAAAB
BAAABB"""),
    # Summer Bargello Wave (over 3) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/news/stitch-of-the-season-a-summer-bargello
    "summer_bargello_wave": dict(label="Summer Bargello Wave (over 3)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={'water': "the ocean, backgrounds: 'We always recommend Bargello stitches for water' (KC Needlepoint, https://www.kcneedlepoint.com/blogs/news/stitch-of-the-season-a-summer-bargello)"}, note='Upright over 3, a PAIR of stitches at every height, step 1 (profile 0,0,1,1,2,2,1,1, repeat 8): a long, gentle swell. Rows touch.', tile="""
AABBBBBB
AAAABBAA
AAAAAAAA
BBAAAAAA
BBBBAABB
BBBBBBBB"""),
    # Summer Bargello Wave (over 5) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/news/stitch-of-the-season-a-summer-bargello
    "summer_bargello_wave_5": dict(label="Summer Bargello Wave (over 5)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={'water': 'the ocean, backgrounds (KC Needlepoint, https://www.kcneedlepoint.com/blogs/news/stitch-of-the-season-a-summer-bargello)'}, note='Same swell as the over-3 version with longer stitches (over 5): faster, flatter bands.', tile="""
AABBBBBB
AAAABBAA
AAAAAAAA
AAAAAAAA
AAAAAAAA
BBAAAAAA
BBBBAABB
BBBBBBBB
BBBBBBBB
BBBBBBBB"""),
    # Waves (upright over 3) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/waves-stitch
    "waves": dict(label="Waves (upright over 3)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={'water': "'meant to mimic waves in the water'; summer and beach designs (KC Needlepoint, https://www.kcneedlepoint.com/blogs/stitch-vault/waves-stitch)"}, note='Upright over 3: a single pointed crest, 3 steps down, a flat trough of 5, 1 step up (profile 0,1,2,3,3,3,3,3,2,1, repeat 10). KC leaves one open thread between rows; this tile has rows touching.', tile="""
ABBBBBBBBB
AABBBBBBBA
AAABBBBBAA
BAAAAAAAAA
BBAAAAAAAB
BBBAAAAABB"""),
    # Bargello Points, vertical (choppy) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water
    "bargello_points": dict(label="Bargello Points, vertical (choppy)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={'water': "worked vertically it looks 'choppier like waves' (KC Needlepoint, https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water)"}, note='Upright over 3, step 1, a sharp zigzag (profile 2,1,0,1, repeat 4). Rows touch.', tile="""
AABA
ABBB
BBBB
BBAB
BAAA
AAAA"""),
    # Bargello Points, horizontal (calm) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water
    "bargello_points_horizontal": dict(label="Bargello Points, horizontal (calm)", verified="reference", approx=None, mini="good", slant={"A": "-", "B": "-"}, uses={'water': "worked horizontally it reads as 'a calmer body of water' (KC Needlepoint, https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water)"}, note='The same zigzag on its side: horizontal stitches over 3.', tile="""
AABBBA
ABBBAA
BBBAAA
ABBBAA"""),
    # Double Hungarian (water batch, 2026-11-09). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/double-hungarian-stitch
    "double_hungarian": dict(label="Double Hungarian", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|", "C": "|", "D": "|"}, uses={'water': 'water, skies, backgrounds, large areas (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/double-hungarian-stitch)'}, note='Hungarian with every column doubled: two upright over 2, two over 4, two over 2; diamonds a half-drop apart, sharing the short pairs. Repeat 8 x 8.', tile="""
AABBBBBB
AAAABBAA
AAAACCAA
AACCCCCC
DDCCCCCC
DDDDCCDD
DDDDBBDD
DDBBBBBB"""),
    # Oriental Straight (upright) (water batch, 2026-11-09). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/oriental-straight-stitch
    "oriental_straight": dict(label="Oriental Straight (upright)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|", "C": "|"}, fold2="ABB", uses={'water': 'water, large areas, mountains (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/oriental-straight-stitch)'}, note="Upright triangle over 6, 4, 2 (A), two filler stitches over 3 (C), then the reversed triangle 2, 4, 6 (B). Repeat 3 x 12; C is its own class so fillers don't chain into the triangles.", tile="""
ACC
AAC
AAA
AAA
AAC
ACC
BCC
BCB
BBB
BBB
BCB
BCC"""),
    # Oriental Straight (horizontal) (water batch, 2026-11-09). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/oriental-straight-stitch
    "oriental_straight_horizontal": dict(label="Oriental Straight (horizontal)", verified="reference", approx=None, mini="good", slant={"A": "-", "B": "-", "C": "-"}, fold2="ABB", uses={'water': 'water, large areas, mountains (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/oriental-straight-stitch)'}, note='The horizontal version from the same Unwind page: the upright tile transposed, stitches worked side to side.', tile="""
AAAAAABBBBBB
CAAAACCCBBCC
CCAACCCBBBBC"""),
    # Horizontal Brick (over 2) (water batch, 2026-11-09). Sources: https://stitchmate.app/guides/brick-stitch-needlepoint; https://www.unwind.studio/blogs/needlepoint-stitches/brick-stitch-brick-horizontal-stitch-and-double-brick-stitch
    "horizontal_brick": dict(label="Horizontal Brick (over 2)", verified="reference", approx=None, mini="good", slant={"A": "-", "B": "-", "C": "-", "D": "-"}, uses={'water': "'horizon-heavy designs (fields, water...)' (Stitchmate, https://stitchmate.app/guides/brick-stitch-needlepoint)"}, note='Horizontal stitches over 2, each row offset by 1.', tile="""
AABB
DCCD"""),
    # Knitting Stitch (2026-11-28, Bear Green plan E). Source: the maker's Knitting stitch diagram (2026-11-27): numbered slanted
    # stitches over 1 across x 2 down, each starting one row below the last (they overlap), columns in V pairs.
    "knitting": dict(label="Knitting Stitch (over 1 x 2, overlapping)", verified="reference", approx=None, mini="good",
                     kind={"A": "knit", "B": "knit"}, slant={"A": "\\", "B": "/"},
                     uses={"clothes": "sweaters, hoodies, hats, mittens: looks like knitted fabric (the maker's diagram, 2026-11-27)"},
                     note="Slanted stitches over 1 column x 2 rows worked down a column, a new stitch starting at EVERY row so they "
                          "overlap; columns alternate \\ and / so each pair makes a V. Over-1 compensating stitch at both ends of a "
                          "column. About as many stitches as tent, about twice the thread. NEW kind 'knit' (bg_patterns.stitch_segments).",
                     tile="AB"),
    # Diagonal Enlarged Cashmere (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/stitch-vault/diagonal-enlarged-cashmere-stitch
    "diagonal_enlarged_cashmere": dict(label="Diagonal Enlarged Cashmere", verified="reference", approx=None, mini="OK", uses={'water': 'water (KC Needlepoint, https://www.kcneedlepoint.com/blogs/stitch-vault/diagonal-enlarged-cashmere-stitch)'}, note="4-wide x 3-tall rectangles of / stitches (1,2,3,3,2,1) chained diagonally; each new rectangle's over-1 corner is the last one's end, so the repeat unit along a row is 2,3,3,2,1. Rows alternate A/B. Repeat 11 x 22.", tile="""
AAAABBBBAAA
AAAABBBBBBB
AAAAAAABBBB
BBBAAAABBBB
BBBAAAAAAAB
BBBBBBAAAAB
AABBBBAAAAA
AABBBBBBBAA
AAAAABBBBAA
BAAAABBBBBB
BAAAAAAABBB
BBBBAAAABBB
BBBBAAAAAAA
BBBBBBBAAAA
AAABBBBAAAA
AAABBBBBBBA
AAAAAABBBBA
BBAAAABBBBB
BBAAAAAAABB
BBBBBAAAABB
ABBBBAAAAAA
ABBBBBBBAAA"""),
    # Hungarian, horizontal (2, 4, 2) (water batch, 2026-11-09). Sources: https://www.serendipityneedleworks.com/needlepoint-stitch-rivers-lakes/
    "horizontal_hungarian": dict(label="Hungarian, horizontal (2, 4, 2)", verified="reference", approx=None, mini="good", slant={"A": "-", "B": "-", "C": "-", "D": "-"}, uses={'water': "rivers and lakes: 'turn it on its side and work it horizontally' (Serendipity Needleworks, https://www.serendipityneedleworks.com/needlepoint-stitch-rivers-lakes/)"}, note='The Hungarian diamond (2, 4, 2) on its side.', tile="""
DAABBCCD
AAAACCCC
DAABBCCD
DDBBBBDD"""),
    # Double Brick (upright pairs over 2) (water batch, 2026-11-09). Sources: https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water; https://www.unwind.studio/blogs/needlepoint-stitches/brick-stitch-brick-horizontal-stitch-and-double-brick-stitch
    "double_brick_2": dict(label="Double Brick (upright pairs over 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|", "C": "|", "D": "|"}, uses={'water': "small areas: 'mimics wave caps on the water' (KC Needlepoint, https://www.kcneedlepoint.com/blogs/news/get-ready-for-the-pool-with-these-fun-stitches-for-water)"}, note='Pairs of upright stitches over 2, each pair dropped 1 (the smaller size of our over-4 Double Brick).', tile="""
AADD
AACC
BBCC
BBDD"""),
    # Long Stitch (horizontal, over 4) (water batch, 2026-11-09). Sources: https://www.unwind.studio/blogs/needlepoint-stitches/long-stitch; https://www.unwind.studio/blogs/needlepoint-stitches/long-stitch-variation-random
    "long_stitch": dict(label="Long Stitch (horizontal, over 4)", verified="reference", approx='free-length stitch: the even over-4 layout is ours, not a published repeat', mini="good", slant={"A": "-", "B": "-", "C": "-"}, uses={'water': 'calm seas, still lakes, reflections, gentle rivers; sunrise and sunset reflections (Unwind Studio, https://www.unwind.studio/blogs/unwind-studio-blog/best-needlepoint-stitches-for-water)'}, note="Unwind's Long Stitch has no repeat: free lengths up to 20 holes, worked across in the direction the water moves. This tile is a stand-in (horizontal over 4, rows offset 2); in the real piece vary the lengths. Use rotate 90 in a field for vertical water like a waterfall.", tile="""
AAAABBBB
CCAAAACC"""),
    # T-Stitch (openwork) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/t-stitch
    "t_stitch": dict(label="T-Stitch (openwork)", verified="reference", approx=None, mini="good", slant={'B': '\\'}, maxlen={'A': 1, 'B': 1}, uses={'sky': 'daytime skies, open blue backgrounds, abstract skies needing subtle movement; a textured look that lets details shine (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/t-stitch)', 'background': 'daytime skies, open blue backgrounds, abstract skies needing subtle movement; a textured look that lets details shine (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/t-stitch)', 'large-areas': 'daytime skies, open blue backgrounds, abstract skies needing subtle movement; a textured look that lets details shine (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/t-stitch)'}, note="Tents on every other intersection; rows alternate / and \\ and step 1, so each pair reads as a little T. '.' = bare canvas (openwork: thread coverage is thin, so pick a canvas color you like).", tile="""
A.
.B"""),
    # Skipped Tent (openwork) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/skipped-tent-stitch
    "skipped_tent": dict(label="Skipped Tent (openwork)", verified="reference", approx=None, mini="good", maxlen={'A': 1}, uses={'background': 'the fast background filler; a light stitch where a background should recede (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/skipped-tent-stitch)', 'sky': 'the fast background filler; a light stitch where a background should recede (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/skipped-tent-stitch)', 'large-areas': 'the fast background filler; a light stitch where a background should recede (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/skipped-tent-stitch)'}, note="Tent stitches on every other intersection, all slanting the same way. '.' = bare canvas.", tile="""
A.
.A"""),
    # Woven Pattern (openwork) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-woven-pattern-stitch
    "woven_pattern": dict(label="Woven Pattern (openwork)", verified="reference", approx=None, mini="good", slant={'A': '-', 'B': '|'}, uses={'sky': 'dusk skies, painted-effect or neutral backgrounds, peaceful scenes (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-woven-pattern-stitch)', 'background': 'dusk skies, painted-effect or neutral backgrounds, peaceful scenes (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-woven-pattern-stitch)', 'large-areas': 'dusk skies, painted-effect or neutral backgrounds, peaceful scenes (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-woven-pattern-stitch)'}, note="A checkerboard of 2x2 blocks, each holding ONE straight stitch over 2: horizontal (A) and upright (B) blocks alternate; the rest of the block is bare canvas ('.'). Which edge of the block the stitch sits on is our convention.", tile="""
B.AA
B...
AAB.
..B."""),
    # Balloon (upright 2, 4, 6, 8) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/balloon-stitch
    "balloon": dict(label="Balloon (upright 2, 4, 6, 8)", verified="reference", approx=None, mini="OK", slant={"A": "|", "B": "|"}, uses={'sky': 'cloudy skies, soft textures, storybook or whimsical designs (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/balloon-stitch)', 'abstracts': 'sculptural, raised texture (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/balloon-stitch)', 'mountains': 'dramatic skies and landscapes (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/balloon-stitch)', 'large-areas': 'dramatic skies and landscapes (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/balloon-stitch)'}, note='Upright stitches 2, 4, 6, 8, 8, 6, 4, 2 centered on one line (a puffy diamond, 8 wide); the next row is half-dropped (4 across, 5 down), so every column totals 10. Repeat 8 x 10.', tile="""
BBBBBBBB
BBBAABBB
BBAAAABB
BAAAAAAB
AAAAAAAA
AAAAAAAA
BAAAAAAB
BBAAAABB
BBBAABBB
BBBBBBBB"""),
    # Bamboo (uprights only) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-bamboo-stitch
    "bamboo": dict(label="Bamboo (uprights only)", verified="reference", approx='the real stitch also lays short horizontal bars (over 3) across the top and bottom of each node pair, on top; work those after', mini="good", slant={"A": "|", "B": "|", "C": "|"}, uses={'background': 'botanical or nature-inspired backgrounds; borders, tree trunks, vertical elements (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-bamboo-stitch)', 'large-areas': 'botanical or nature-inspired backgrounds; borders, tree trunks, vertical elements (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-bamboo-stitch)', 'abstracts': 'gentle structure and balance (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-bamboo-stitch)', 'clothes': 'Unwind tags it clothes (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-bamboo-stitch)'}, note='Two uprights over 6, then two over 2 (the short pair = the bamboo node); the next column pair is half-dropped 4. Repeat 4 x 8.', tile="""
AABB
AABB
AACC
AACC
AABB
AABB
CCBB
CCBB"""),
    # Oatmeal (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/oatmeal-stitch
    "oatmeal": dict(label="Oatmeal", verified="reference", approx=None, mini="too big for a mini (24-stitch repeat)", slant={'D': '\\'}, uses={'background': 'a soft, slightly raised texture for backgrounds (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/oatmeal-stitch)', 'large-areas': 'a soft, slightly raised texture for backgrounds (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/oatmeal-stitch)'}, note='4x4 / squares (1,2,3,4,3,2,1) chained corner to corner (A, B, C), with 3x3 \\ squares (D, 1,2,3,2,1) in between. The diagram shows one 7x7 motif; the lattice is inferred and fits with no gaps. Repeat 24 x 24.', tile="""
BAAADDDCCCCDDDBBBBDDDBBB
AAAADDDCCCCDDDBBBBAAADDD
AAAADDDCCCCAAADDDAAAADDD
AAAABBBDDDAAAADDDAAAADDD
DDDBBBBDDDAAAADDDAAAABBB
DDDBBBBDDDAAAABBBDDDBBBB
DDDBBBBAAADDDBBBBDDDBBBB
CCCDDDAAAADDDBBBBDDDBBBB
CCCDDDAAAADDDBBBBAAADDDC
CCCDDDAAAABBBDDDAAAADDDC
CCCAAADDDBBBBDDDAAAADDDC
DDAAAADDDBBBBDDDAAAABBBD
DDAAAADDDBBBBAAADDDBBBBD
DDAAAABBBDDDAAAADDDBBBBD
CCDDDBBBBDDDAAAADDDBBBBC
CCDDDBBBBDDDAAAABBBDDDCC
CCDDDBBBBCCCDDDBBBBDDDCC
CCAAADDDCCCCDDDBBBBDDDCC
DAAAADDDCCCCDDDBBBBAAADD
DAAAADDDCCCCAAADDDAAAADD
DAAAABBBDDDAAAADDDAAAADD
BDDDBBBBDDDAAAADDDAAAABB
BDDDBBBBDDDAAAABBBDDDBBB
BDDDBBBBCCCDDDBBBBDDDBBB"""),
    # Brighton (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/brighton-stitch
    "brighton": dict(label="Brighton", verified="reference", approx=None, mini="OK", slant={'A': '\\'}, kind={'B': 'cross'}, uses={'water': 'water, fields, modern abstract backgrounds (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/brighton-stitch)', 'large-areas': 'water, fields, modern abstract backgrounds (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/brighton-stitch)', 'abstracts': 'Unwind tags it abstracts (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/brighton-stitch)'}, note='Diamonds of diagonal stitches (2, 3, 4, 3, 2 per quadrant, the quadrants slanting alternately) around an upright cross over 2 (B); the outer over-4 stitch is shared with the next diamond. Repeat 8 x 8.', tile="""
AAABBCCC
AAAACCCC
AAAACCCC
BAAACCCB
BCCCAAAB
CCCCAAAA
CCCCAAAA
CCCBBAAA"""),
    # Criss Cross Hungarian (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-criss-cross-hungarian-stitch
    "criss_cross_hungarian": dict(label="Criss Cross Hungarian", verified="reference", approx='C is really a small X over 1; drawn as a tent (the page offers half-cross as the easier option)', mini="good", slant={'B': '\\'}, maxlen={'C': 1}, uses={'clothes': "jacket panels, skirt patches, sweater yokes: a 'fabric' texture (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-criss-cross-hungarian-stitch)", 'large-areas': "jacket panels, skirt patches, sweater yokes: a 'fabric' texture (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/needlepoint-criss-cross-hungarian-stitch)"}, note='Slanted Hungarian units (2, 3, 2) alternating / (A) and \\ (B); C = the filler cell between them. Repeat 4 x 4.', tile="""
BCBB
BAAB
AAAC
AABB"""),
    # Mosaic Checker (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/mosaic-checker-stitch
    "mosaic_checker": dict(label="Mosaic Checker", verified="reference", approx=None, mini="good", maxlen={'B': 1}, uses={'flowers': 'graphic, modern florals (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/mosaic-checker-stitch)', 'large-areas': 'Unwind tags it large-areas (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/mosaic-checker-stitch)'}, note='Checkerboard of 2x2 blocks: Mosaic (1, 2, 1) blocks (A) alternate with 4-tent blocks (B), all slanting /.', tile="""
AABB
AABB
BBAA
BBAA"""),
    # Serendipity (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/serendipity-stitch
    "serendipity": dict(label="Serendipity", verified="reference", approx=None, mini="good", slant={'A': '\\'}, fold2="ABB", uses={'abstracts': 'unique, eye-catching texture (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/serendipity-stitch)', 'clothes': 'Unwind tags it clothes and large areas (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/serendipity-stitch)', 'large-areas': 'Unwind tags it clothes and large areas (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/serendipity-stitch)'}, note='A / plus of 5 cells (over 2, tent, over 2; B and C so touching pluses stay apart) beside a \\ reversed mosaic (A, 1, 2, 1). Repeat 3 x 3 (drawn 6 x 6).', tile="""
AACAAB
AABAAC
CBBBCC
AABAAC
AACAAB
BCCCBB"""),
    # Old Florentine (upright 2 and 6) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/old-florentine-stitch
    "old_florentine": dict(label="Old Florentine (upright 2 and 6)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={'background': 'backgrounds, abstracts, mountains (beginner-friendly) (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/old-florentine-stitch)', 'abstracts': 'backgrounds, abstracts, mountains (beginner-friendly) (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/old-florentine-stitch)', 'mountains': 'backgrounds, abstracts, mountains (beginner-friendly) (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/old-florentine-stitch)', 'large-areas': 'backgrounds, abstracts, mountains (beginner-friendly) (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/old-florentine-stitch)'}, note='Pairs of uprights over 2 and over 6 centered on the same line; the next row is 4 down with short and long swapped. Repeat 4 x 8.', tile="""
BBAA
BBAA
AAAA
AAAA
BBAA
BBAA
BBBB
BBBB"""),
    # Reversed Cobblestone (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/reversed-cobblestone-stitch
    "reversed_cobblestone": dict(label="Reversed Cobblestone", verified="reference", approx=None, mini="OK", uses={'sky': 'skies and mountains (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/reversed-cobblestone-stitch)', 'mountains': 'skies and mountains (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/reversed-cobblestone-stitch)', 'large-areas': 'skies and mountains (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/reversed-cobblestone-stitch)'}, note='Motifs of 7 / diagonals over 2, 2, 4, 4, 4, 2, 2, all centered on one line; long-stitch tips meet. Lattice from 3 motifs in the diagram. Repeat 10 x 20.', tile="""
BBBBAAABBB
BBBCCCBBBB
CCCCCCCBBB
CCCCCCAAAC
CCCAAAAAAA
BBAAAAAAAB
BBBAAABBBB
BBCCCBBBBB
CCCCCCBBBC
CCCCCDDDCC
CCDDDDDDDC
ADDDDDDDAA
AADDDAAAAA
ABBBAAAAAA
BBBBBAAABB
BBBBCCCBBB
BCCCCCCCBB
CCCCCCCAAA
ACCCAAAAAA
BBBAAAAAAA"""),
    # Corduroy (Unwind: over 3 + tent column) (Unwind batch, 2026-11-09; measured off the diagram, every run checked). Source: https://www.unwind.studio/blogs/needlepoint-stitches/corduroy-stitch
    "corduroy_unwind": dict(label="Corduroy (Unwind: over 3 + tent column)", verified="reference", approx=None, mini="good", slant={'B': '\\'}, maxlen={'B': 1}, uses={'background': 'backgrounds with their own character (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/corduroy-stitch)', 'large-areas': 'backgrounds with their own character (Unwind Studio, https://www.unwind.studio/blogs/needlepoint-stitches/corduroy-stitch)'}, note="Unwind's diagram: a 3-wide band of / over 3, then a column of \\ tents. Our 'corduroy' is the over-2 version.", tile="""
BAAA
BAAA"""),
    "corduroy_eva": dict(label="Corduroy (Eva Howard: over 2 + tent column)", verified="reference", approx=None, mini="good", slant={'B': '\\'}, maxlen={'B': 1}, uses={'background': "Eva Howard, 9 Background Stitches for Beginners: 'ideal for backgrounds, especially on canvases with words' (https://evahoward.com/blogs/crafts-diy/9-background-stitches-for-beginners)"}, note="Eva Howard's card: a 2-wide band of / over 2, then a column of short \\ stitches over 1 (opposite slant). Added 2026-12-07; our older 'corduroy' prints that column the same slant.", tile="""
BAA
BAA"""),
    # Eva Howard batch (2026-12-07): charted hole by hole from her numbered stitch cards; exact cover checked. Source: https://evahoward.com/blogs/crafts-diy/9-background-stitches-for-beginners
    "bargello_line": dict(label="Bargello Line (upright over 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, maxlen={"A": 2, "B": 2}, uses={"background": "Eva Howard: 'an easy to compensate background stitch that moves quickly' (https://evahoward.com/blogs/crafts-diy/9-background-stitches-for-beginners)"}, note="Upright stitches over 2; column tops step 0, 0, 1, 2, 3, 3, 2, 1 (repeat 8), rows stack, two colors alternate by row (Eva Howard card). Tile 8 x 4.", tile="""
AABBAABB
AAABBBBA
BBAABBAA
BBBAAAAB"""),
    "pavilion_diamonds": dict(label="Pavilion Diamonds (upright 1, 3, 5, 3)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={"background": "Eva Howard: 'a wonderful stitch when you want to work through a background quickly' (https://evahoward.com/blogs/crafts-diy/9-background-stitches-for-beginners)"}, note="Upright stitches over 1, 3, 5, 3 centered on one line make a row of diamonds; the next row (second color) sits 3 lower and 2 over so the diamonds lock together (Eva Howard card). Tile 4 x 6.", tile="""
AAAA
BAAA
BBAB
BBBB
BBAB
BAAA"""),
    "damask": dict(label="Damask (L units over 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "-", "C": "|", "D": "-"}, maxlen={"A": 2, "B": 2, "C": 2, "D": 2}, uses={"background": "Eva Howard: looks wonderful as a background; works with any thread (https://evahoward.com/blogs/crafts-diy/9-background-stitches-for-beginners)"}, note="Each unit = an upright over 2 plus a horizontal over 2 from the same corner hole (an L); units step 1 down + 1 right in diagonal bands, bands 4 apart, two colors alternate (A/B one band, C/D the next). Eva: it looks best tone on tone. Tile 8 x 8.", tile="""
ABBCCDDA
AABBCCDD
DAABBCCD
DDAABBCC
CDDAABBC
CCDDAABB
BCCDDAAB
BBCCDDAA"""),
    # Second batch from the web search (2026-12-07), charted from each source's own diagram; exact cover checked.
    "hungarian_diamond": dict(label="Hungarian Diamond (upright 2, 4, 6, 4, 2)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|", "C": "|", "D": "|"}, uses={"background": "Unwind Studio (https://www.unwind.studio/blogs/needlepoint-stitches/hungarian-diamond-stitch)"}, note="Five upright stitches over 2, 4, 6, 4, 2 make a diamond; one column is left for the next row, whose diamonds (second color) sit 3 over and 3 down and fit the spaces (Unwind: 'skip one, three, five, three, one'). Rows of diamonds alternate A/C and B/D so stacked columns don't merge into one long stitch. Tile 6 x 12.", tile="""
AAAAAB
BAAABB
BBABBB
BBCBBB
BCCCBB
CCCCCB
CCCCCD
DCCCDD
DDCDDD
DDADDD
DAAADD
AAAAAD"""),
    "tent_cross_check": dict(label="Tent-Cross Check (over 1)", verified="reference", approx=None, mini="good", kind={"A": "x"}, maxlen={"B": 1}, uses={"background": "Poppy Monk: textured stitch for small spaces, looks like shrubbery (https://poppymonkneedlepointkits.com/pages/needlepoint-stitch-library)"}, note="A checkerboard of diagonal cross stitches (A) and / tent stitches (B), both over 1; each row is offset by one (Poppy Monk chart). Tile 2 x 2.", tile="""
AB
BA"""),
    "staggered_straight": dict(label="Staggered Straight (openwork, horizontal over 1)", verified="reference", approx=None, mini="good", slant={"A": "-"}, maxlen={"A": 1}, uses={"background": "Poppy Monk: like Skip Tent but straight; can be worked as darning or turned vertical (https://poppymonkneedlepointkits.com/pages/needlepoint-stitch-library)"}, note="Horizontal stitches over 1 on every other hole, each row offset by one; canvas shows between (openwork). Poppy Monk chart. '.' = bare canvas. Tile 2 x 2.", tile="""
A.
.A"""),
    "skip_cross": dict(label="Skip Cross (openwork, cross over 1)", verified="reference", approx=None, mini="good", kind={"A": "x"}, uses={"background": "Poppy Monk: like Skip Tent but 'heartier', a full cross stitch skipped (https://poppymonkneedlepointkits.com/pages/needlepoint-stitch-library)"}, note="Diagonal cross stitches over 1 on every other intersection, checkerboard; canvas shows between. Poppy Monk chart. '.' = bare canvas. Tile 2 x 2.", tile="""
A.
.A"""),
    # Guide-named stitches charted 2026-12-07 from source diagrams (reference/stitch_candidates/diagrams); exact cover checked.
    "slanted_gobelin": dict(label="Slanted Gobelin (over 2 x 1)", verified="reference", approx=None, mini="good", kind={"A": "slant2", "B": "slant2"}, slant={"A": "/", "B": "/"}, uses={"background": "Unwind Studio (https://www.unwind.studio/blogs/needlepoint-stitches/slanted-gobelin-stitch)"}, note="Each stitch goes 2 threads down and 1 across (Unwind); rows worked back and forth, the next row's tops in the last row's bottom holes (no overlap). Rows alternate A/B. Tile 1 x 4.", tile="""
A
A
B
B"""),
    "encroaching_gobelin": dict(label="Encroaching Gobelin (over 2 x 1, rows overlap)", verified="reference", approx=None, mini="good", kind={"A": "knit"}, slant={"A": "/"}, uses={"background": "Unwind Studio (https://www.unwind.studio/blogs/needlepoint-stitches/encroaching-slanted-gobelin-stitch)"}, note="Slanted stitches 2 down x 1 across; each new row starts 1 thread higher than the last row's bottoms, so its tops sit between the stitches above (Unwind + Needlepointer charts). Same geometry as our knit kind with one slant. Tile 1 x 1.", tile="""
A"""),
    "double_parisian": dict(label="Double Parisian (upright pairs over 2 and 4)", verified="reference", approx=None, mini="good", slant={"A": "|", "B": "|"}, uses={"background": "KC Needlepoint (https://www.kcneedlepoint.com/blogs/stitch-vault/double-parisian-stitch)"}, note="Pairs of upright stitches over 2 and over 4 alternate across a row, the long pair reaching 1 above and 1 below the short pair; the next row (B) puts short pairs under long pairs (KC text + Needlepointer chart). Tile 4 x 6.", tile="""
BBAA
AAAA
AAAA
BBAA
BBBB
BBBB"""),
    "chequer": dict(label="Chequer (Scotch + tent squares)", verified="reference", approx=None, mini="good", maxlen={"B": 1}, uses={"background": "Unwind Studio (https://www.unwind.studio/blogs/needlepoint-stitches/chequer-stitch)"}, note="4 x 4 Scotch squares (1, 2, 3, 4, 3, 2, 1) checkered with 4 x 4 squares of 16 tent stitches, every Scotch square has tent squares above, below and beside it (Unwind). Tile 8 x 8.", tile="""
AAAABBBB
AAAABBBB
AAAABBBB
AAAABBBB
BBBBAAAA
BBBBAAAA
BBBBAAAA
BBBBAAAA"""),
    # 3-color "unit" versions (verify_group3.md): class = (bx + 2*by) mod 3, so no two same-color boxes touch along "/"
    # and every box reads on its own (2 colors can't do that: same-color boxes chain corner to corner)
    "scotch_3color": dict(label="Scotch, 3 colors (every box separate)", verified="reference", approx=None, mini="good", tile="""
AAABBBCCC
AAABBBCCC
AAABBBCCC
CCCAAABBB
CCCAAABBB
CCCAAABBB
BBBCCCAAA
BBBCCCAAA
BBBCCCAAA"""),
    "mosaic_3color": dict(label="Mosaic, 3 colors (every unit separate)", verified="reference", approx=None, mini="good", tile="""
AABBCC
AABBCC
CCAABB
CCAABB
BBCCAA
BBCCAA"""),
    "mosaic_square": dict(label="Mosaic Square", verified="card", mini="good", kind={"C": "cross"},
        approx="C = accent: an upright cross over 2 where four squares meet", fold2="ABM", tile="""
CCAACCBB
CCBBCCAA
ABBBBAAA
ABBBBAAA
CCBBCCAA
CCAACCBB
BAAAABBB
BAAAABBB"""),
}


def tile_rows(name):
    rows = [r for r in STITCHES[name]["tile"].strip().splitlines()]
    assert len({len(r) for r in rows}) == 1, f"{name}: ragged tile"
    return rows


def classes(name):
    return sorted({ch for r in tile_rows(name) for ch in r})


def stitches_for(use):
    """Keys of the stitches recommended for `use` (e.g. "water"), in library order."""
    return [k for k, st in STITCHES.items() if use in st.get("uses", {})]


# What Unwind Studio recommends each stitch FOR (2026-11-09): its stitch library's subject tags plus its "best stitches for X"
# articles (https://www.unwind.studio/blogs/unwind-studio-blog). Merged into "uses" without overwriting a use already written above.
_UW = "https://www.unwind.studio/blogs/needlepoint-stitches/"
_UNWIND_PAGES = {   # Unwind stitch page -> our keys
    "bargello-wave": ["bargello_wave", "bargello_wave_horizontal"],
    "brick-stitch-brick-horizontal-stitch-and-double-brick-stitch": ["brick", "horizontal_brick", "double_brick", "double_brick_2"],
    "florentine-stitch": ["bargello_flame"],
    "byzantine-stitch": ["byzantine", "byzantine_4step", "byzantine_wide", "byzantine_classic", "byzantine_3"],
    "cashmere-stitch": ["cashmere"], "corduroy-stitch": ["corduroy"], "diagonal-cashmere-stitch": ["diagonal_cashmere"],
    "diagonal-mosaic-stitch": ["diagonal_mosaic"], "diagonal-triple-parisian-stitch": ["diagonal_triple_parisian"],
    "double-hungarian-stitch": ["double_hungarian"], "gobelin-stitch": ["upright_gobelin"],
    "hungarian-grounding-stitch": ["hungarian_ground"], "hungarian-stitch": ["hungarian", "horizontal_hungarian"],
    "jacquard-stitch": ["jacquard"], "long-stitch": ["long_stitch"], "milanese-stitch": ["diagonal_milanese"],
    "moorish-stitch": ["moorish"], "mosaic-stitch-plus-reverse-mosaic-stitch": ["mosaic", "reversed_mosaic", "mosaic_3color"],
    "needlepoint-diagonal-scotch-stitch": ["diagonal_scotch"], "needlepoint-french-knot-stitch": ["french_knot_alt", "french_knot_scatter"],
    "needlepoint-nobuko-stitch": ["nobuko"], "oriental-stitch": ["oriental"],
    "oriental-straight-stitch": ["oriental_straight", "oriental_straight_horizontal"], "parisian-stitch": ["parisian"],
    "rice-stitch": ["rice_4"], "scotch-stitch-plus-reversed-scotch-stitch": ["scotch", "alternating_scotch", "scotch_3color"],
    "souffle-stitch": ["souffle"], "upright-cross-stitch-plus-diagonal-upright-cross-stitch": ["upright_cross"],
    "wicker-stitch": ["wicker"],
}
_UNWIND_TAGS = {    # Unwind subject tags per stitch page (index filter, read 2026-11-09); "skies" is our "sky"
    "bargello-wave": "background water", "florentine-stitch": "background large-areas", "brick-stitch-brick-horizontal-stitch-and-double-brick-stitch": "large-areas mountains sky small-areas water",
    "byzantine-stitch": "abstracts background large-areas small-areas", "cashmere-stitch": "background flowers large-areas small-areas",
    "corduroy-stitch": "background large-areas", "diagonal-cashmere-stitch": "abstracts animals background flowers large-areas small-areas",
    "diagonal-mosaic-stitch": "background flowers large-areas small-areas", "diagonal-triple-parisian-stitch": "large-areas sky water",
    "double-hungarian-stitch": "background large-areas sky water", "gobelin-stitch": "background large-areas small-areas",
    "hungarian-grounding-stitch": "large-areas mountains", "hungarian-stitch": "abstracts background flowers large-areas small-areas",
    "jacquard-stitch": "abstracts background large-areas small-areas", "long-stitch": "abstracts animals water",
    "milanese-stitch": "abstracts large-areas", "moorish-stitch": "background large-areas",
    "mosaic-stitch-plus-reverse-mosaic-stitch": "background flowers large-areas small-areas",
    "needlepoint-diagonal-scotch-stitch": "background large-areas small-areas", "needlepoint-french-knot-stitch": "animals flowers small-areas",
    "needlepoint-nobuko-stitch": "background large-areas sky water", "oriental-stitch": "large-areas",
    "oriental-straight-stitch": "large-areas mountains water", "parisian-stitch": "background flowers large-areas small-areas",
    "rice-stitch": "clothes flowers large-areas", "scotch-stitch-plus-reversed-scotch-stitch": "background large-areas small-areas",
    "souffle-stitch": "large-areas", "upright-cross-stitch-plus-diagonal-upright-cross-stitch": "flowers large-areas small-areas",
    "wicker-stitch": "abstracts background clothes large-areas",
}
_A = "https://www.unwind.studio/blogs/unwind-studio-blog/"
_UNWIND_ARTICLES = {  # (use, our keys, what the article says it's best for, article)
    ("sky", ("long_stitch",), "sunsets, gradients, stylized skies", "best-needlepoint-stitches-for-skies"),
    ("sky", ("nobuko",), "sunsets, sunrise skies, windy or expressive scenes", "best-needlepoint-stitches-for-skies"),
    ("background", ("nobuko",), "nature backgrounds like water or even snow", "best-needlepoint-stitches-for-background-areas"),
    ("background", ("brick",), "beginner-friendly background stitch that still impresses", "best-needlepoint-stitches-for-background-areas"),
    ("background", ("scotch",), "a lot of dimension as a background stitch", "best-needlepoint-stitches-for-background-areas"),
    ("background", ("mosaic",), "quickly covers large areas: a neat, full background", "best-needlepoint-stitches-for-background-areas"),
    ("background", ("corduroy",), "backgrounds with their own character", "best-needlepoint-stitches-for-background-areas"),
    ("background", ("wicker",), "decorative background with a woven look", "best-needlepoint-stitches-for-background-areas"),
    ("mountains", ("brick",), "rocky mountain bases", "the-best-needlepoint-stitches-for-mountain-designs"),
    ("mountains", ("double_brick", "double_brick_2"), "strong, dramatic cliffs or slopes", "the-best-needlepoint-stitches-for-mountain-designs"),
    ("mountains", ("horizontal_brick",), "ridges and layers, movement and flow", "the-best-needlepoint-stitches-for-mountain-designs"),
    ("mountains", ("long_stitch",), "sweeping lines of peaks and slopes", "the-best-needlepoint-stitches-for-mountain-designs"),
    ("abstracts", ("long_stitch",), "sweeping shapes, large blocks of color", "best-needlepoint-stitches-for-abstracts"),
    ("abstracts", ("wicker",), "visual weight", "best-needlepoint-stitches-for-abstracts"),
    ("abstracts", ("byzantine",), "sharp, dynamic movement", "best-needlepoint-stitches-for-abstracts"),
    ("animals", ("long_stitch",), "fur, feathers, manes, tails, movement", "best-needlepoint-stitches-for-animals"),
    ("animals", ("cashmere", "diagonal_cashmere"), "smooth short-haired animals, ears, noses", "best-needlepoint-stitches-for-animals"),
    ("clothes", ("wicker",), "structured jackets, vests, straw hats or baskets", "best-needlepoint-stitches-for-clothes"),
    ("flowers", ("mosaic",), "small petals and leaves", "best-needlepoint-stitches-for-flowers"),
    ("flowers", ("diagonal_mosaic",), "petals with movement", "best-needlepoint-stitches-for-flowers"),
    ("flowers", ("french_knot_alt", "french_knot_scatter"), "flower centers, tiny buds", "best-needlepoint-stitches-for-flowers"),
    ("flowers", ("long_stitch",), "smooth, flowing petals", "best-needlepoint-stitches-for-flowers"),
    ("flowers", ("upright_cross",), "stylized flowers", "best-needlepoint-stitches-for-flowers"),
    ("large-areas", ("byzantine",), "geometric patterns, architecture, bold backgrounds", "best-needlepoint-stitches-for-large-areas"),
    ("large-areas", ("moorish",), "modern abstracts, tiled patterns, large solid backgrounds", "best-needlepoint-stitches-for-large-areas"),
    ("large-areas", ("long_stitch",), "large color blocks, skies, gradients, minimalist designs", "best-needlepoint-stitches-for-large-areas"),
}


def _merge_unwind():
    for use, keys, why, art in _UNWIND_ARTICLES:          # article wording first: it says WHY
        for k in keys:
            STITCHES[k].setdefault("uses", {}).setdefault(use, f"{why} (Unwind Studio, {_A}{art})")
    for page, keys in _UNWIND_PAGES.items():
        for use in _UNWIND_TAGS[page].split():
            for k in keys:
                STITCHES[k].setdefault("uses", {}).setdefault(use, f"Unwind Studio tags it '{use}' ({_UW}{page})")


_merge_unwind()


# ---- sideways copies (2026-11-27, Verdant Map sampler) ----------------------------------------------------------------
# the maker avoids upright stitches (they cover poorly for her), so these upright-only stitches also exist turned on their
# side: the tile transposed, every "|" class worked as "-" (side to side). Same stitch, same counts, horizontal rows.
SIDEWAYS = ("double_brick", "parisian", "old_florentine")


def _add_sideways():
    for k in SIDEWAYS:
        st = STITCHES[k]; rows = tile_rows(k)
        STITCHES[k + "_sideways"] = dict(st, label=st["label"].split(" (")[0] + " (sideways)",
                                         slant={c: "-" for c in st.get("slant", {})},
                                         tile="\n".join("".join(r[x] for r in rows) for x in range(len(rows[0]))),
                                         note=f"{k} turned on its side (tile transposed, stitches worked side to side).")


_add_sideways()
