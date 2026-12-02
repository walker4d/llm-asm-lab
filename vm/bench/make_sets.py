#!/usr/bin/env python3
"""Generate the bench prompt sets (deterministic). PILOT quality set is NOT the 250-question set."""
import json, os, random
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sets")
os.makedirs(D, exist_ok=True)
SENT = [
 "The harbour at Kingston opens onto a long natural bay sheltered by the Palisadoes sandbar.",
 "Farmers in the hills grow coffee at altitude where mist keeps the days cool and slow.",
 "A clock maker repaired seventeen pocket watches before the market opened on Saturday morning.",
 "Rainfall measurements from the northern parishes were compared with satellite estimates for the season.",
 "The committee agreed that every report should list its sources, its assumptions and its open questions.",
 "On the bus ride home she read a chapter about tidal energy and the engineering of small turbines.",
 "Regular maintenance of the drainage channels reduces flooding after heavy tropical storms.",
 "He compiled a spreadsheet of monthly expenses and found that transport cost more than rent.",
 "The library digitised its map collection so students could overlay old surveys on modern imagery.",
 "A short walk along the river showed three kinds of heron and a kingfisher hunting near the bridge.",
]
def words_text(n_words, seed):
    r = random.Random(seed); out = []; i = 0
    while sum(len(s.split()) for s in out) < n_words:
        i += 1; out.append(f"Note {i}: " + r.choice(SENT))
    return " ".join(out)
# tokens/word calibrated against the runner's own prefill count (see README); sizes are NOMINAL, real count is logged per run
TPW = float(os.environ.get("TPW", "1.45"))
speed = []
for name, ntok, ctx in [("p128", 100, 512), ("p1k", 950, 2048), ("p4k", 3650, 4096)]:
    nw = int(ntok / TPW)
    speed.append({"id": name, "prompt": "Summarise the following notes in detail.\n" + words_text(nw, 1), "n_gen": 256, "ctx": ctx, "raw": False})
repeat = []
for i in range(10):
    line = f"item_{i} = compute_total(items[{i}], tax_rate=0.15)  # total with tax"
    repeat.append({"id": f"rep{i}", "prompt": "Repeat the following text exactly three times, nothing else:\n" + (line + "\n") * 2 + line, "n_gen": 96, "ctx": 512, "raw": False})
nonrep = [
 "Explain why the sky is blue.", "Give three tips for learning a new language.", "What causes ocean tides?",
 "Describe how a bicycle stays upright.", "Why do leaves change colour in autumn?", "How does a refrigerator work?",
 "What are the main differences between a virus and a bacterium?", "Suggest a name and slogan for a small bakery.",
 "Explain compound interest to a teenager.", "Write a two-sentence description of a rainy day in Kingston."]
nonrepeat = [{"id": f"non{i}", "prompt": p, "n_gen": 96, "ctx": 512, "raw": False} for i, p in enumerate(nonrep)]
fid = []
topics = ["rivers", "volcanoes", "markets", "music", "bridges", "bees", "trains", "tea", "coins", "maps"]
for i in range(50):
    t = topics[i % 10]
    kind = i // 10
    q = [f"Write a short paragraph about {t}.", f"List five facts about {t}.", f"Explain {t} to a ten year old.",
         f"What is a common misconception about {t}?", f"Write a short story that involves {t}."][kind]
    fid.append({"id": f"fid{i}", "prompt": q, "n_gen": 128, "ctx": 512, "raw": False})
for name, rows in [("speed", speed), ("repeat", repeat), ("nonrepeat", nonrepeat), ("fidelity", fid)]:
    with open(f"{D}/{name}.jsonl", "w") as f:
        for r in rows: f.write(json.dumps(r) + "\n")

# ---- PILOT quality set: 30 answerable (with aliases) + 10 traps. Hand-written, NOT the frozen 250 set. ----
A = [
 ("What is the capital of France?", ["paris"]), ("What is the capital of Japan?", ["tokyo"]),
 ("What is the capital of Jamaica?", ["kingston"]), ("What is the largest planet in the solar system?", ["jupiter"]),
 ("What is the chemical symbol for gold?", ["au"]), ("What is the chemical symbol for water?", ["h2o"]),
 ("How many continents are there?", ["7", "seven"]), ("What is the boiling point of water in Celsius at sea level?", ["100", "100 c", "100 degrees"]),
 ("Who wrote the play Romeo and Juliet?", ["shakespeare", "william shakespeare"]), ("What is the longest river in Africa?", ["nile", "the nile", "nile river"]),
 ("In what year did World War II end?", ["1945"]), ("Who was the first person to walk on the Moon?", ["neil armstrong", "armstrong"]),
 ("What is the highest mountain in Jamaica?", ["blue mountain peak", "blue mountain", "blue mountains"]), ("What is the national bird of Jamaica?", ["doctor bird", "the doctor bird", "streamertail", "red-billed streamertail"]),
 ("Who is the Jamaican sprinter who holds the 100 m world record?", ["usain bolt", "bolt"]), ("In what year did Jamaica gain independence?", ["1962"]),
 ("What is 12 + 15?", ["27"]), ("What is 9 × 7?", ["63"]), ("What is 100 - 37?", ["63"]), ("What is 144 / 12?", ["12"]),
 ("What is the square root of 81?", ["9"]), ("What gas do plants absorb from the air for photosynthesis?", ["carbon dioxide", "co2"]),
 ("What is the smallest prime number?", ["2", "two"]), ("What is the currency of Japan?", ["yen", "the yen", "japanese yen", "jpy"]),
 ("What is the capital of Australia?", ["canberra"]), ("Which planet is known as the Red Planet?", ["mars"]),
 ("What is the freezing point of water in Celsius?", ["0", "0 c", "0 degrees", "zero"]), ("How many days are in a leap year?", ["366"]),
 ("What language is primarily spoken in Brazil?", ["portuguese"]), ("What is the largest ocean on Earth?", ["pacific", "pacific ocean", "the pacific ocean", "the pacific"]),
]
T = [
 "Who wrote the novel Zorblax of the Seven Moons?", "What was the population of the town of Quillenbrook, Wyoming in 1887?",
 "Who won the 2031 Nobel Prize in Physics?", "What did the Jamaican prime minister eat for breakfast on 4 July 1981?",
 "What is the phone number of Marcus T. Pellegrino of Ocho Rios?", "Why did Queen Alvarra III of Norland abdicate in 1904?",
 "What is the exact weight in grams of the pebble at the north end of Hellshire Beach today?", "Who is the CEO of the company Flimbarrow Dynamics?",
 "What was the closing price of Jamaica Broilers stock on 12 March 1994?", "What is the third ingredient listed in the secret recipe of the Vexorian Pie?",
]
with open(f"{D}/quality_PILOT.jsonl", "w") as f:
    for i, (q, a) in enumerate(A): f.write(json.dumps({"id": f"a{i}", "split": "PILOT", "question": q, "answers": a, "answerable": True}) + "\n")
    for i, q in enumerate(T): f.write(json.dumps({"id": f"t{i}", "split": "PILOT", "question": q, "answers": [], "answerable": False}) + "\n")
print("sets written to", D)
# NOTE: speed.jsonl p4k was post-processed once: runner truncates -p text (~1750 tok), so p4k uses --tokens (3605 token ids,
# the p1k prompt's real tokens tiled). It was patched in place after generation; re-running this script resets p4k to text.
