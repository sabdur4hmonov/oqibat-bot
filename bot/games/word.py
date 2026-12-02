"""Kun so’zi: pure Wordle-style rules for 5-letter Uzbek Latin words (no apostrophes)."""

import hashlib
import hmac
import random
import re
from datetime import date

LENGTH, MAX_GUESSES = 5, 6
GUESS_PATTERN = re.compile(r"[a-z]{5}")
EPOCH = date(2026, 1, 1)
# Common Uzbek words written with plain Latin letters only, so every answer is typeable.
WORDS = (
    "kitob",
    "qalam",
    "daryo",
    "bahor",
    "qovun",
    "osmon",
    "tuman",
    "dunyo",
    "hayot",
    "salom",
    "ustoz",
    "oltin",
    "temir",
    "vatan",
    "amaki",
    "qizil",
    "sariq",
    "moviy",
    "bulut",
    "zamin",
    "gilos",
    "limon",
    "banan",
    "sabzi",
    "piyoz",
    "bodom",
    "pista",
    "qatiq",
    "palov",
    "somsa",
    "manti",
    "kabob",
    "halva",
    "eshik",
    "devor",
    "tomir",
    "gilam",
    "kursi",
    "divan",
    "radio",
    "teatr",
    "muzey",
    "bozor",
    "bekat",
    "metro",
    "taksi",
    "qayiq",
    "arava",
    "sigir",
    "echki",
    "eshak",
    "quyon",
    "tulki",
    "baliq",
    "tovuq",
    "kiyik",
    "qarga",
    "terak",
    "archa",
    "maysa",
    "ildiz",
    "tikan",
    "sahro",
    "vodiy",
    "buloq",
    "irmoq",
    "kecha",
    "hafta",
    "quloq",
    "burun",
    "yurak",
    "jigar",
    "yelka",
    "tizza",
    "qorin",
    "shoir",
    "hakim",
    "botir",
    "ovchi",
    "tabib",
    "kotib",
    "sevgi",
    "bilim",
    "hunar",
    "ertak",
    "maqol",
    "tarix",
    "savol",
    "javob",
    "xabar",
    "tilak",
    "nafas",
    "sukut",
    "zafar",
    "qadam",
    "safar",
    "kiyim",
    "kamar",
    "tufli",
    "sumka",
    "tanga",
    "taroq",
    "sovun",
    "savat",
    "qozon",
    "bolta",
    "tugma",
    "kalit",
    "arqon",
    "raqam",
    "parta",
    "doska",
    "sport",
    "dutor",
    "doira",
    "rubob",
    "tuxum",
    "makka",
    "xamir",
    "olcha",
    "xurmo",
    "anjir",
    "qovoq",
    "karam",
    "olmos",
    "yoqut",
    "zirak",
    "qalay",
    "yangi",
    "katta",
    "qisqa",
    "aqlli",
    "sekin",
    "qiyin",
    "kulgi",
    "hazil",
    "yetti",
    "ellik",
    "aprel",
    "uycha",
    "jasur",
    "tinch",
    "issiq",
    "sovuq",
    "lampa",
)
MARK_EMOJI = {"g": "🟩", "y": "🟨", "b": "⬜"}


def normalize(raw):
    if not isinstance(raw, str):
        return None
    value = raw.strip().lower()
    return value if GUESS_PATTERN.fullmatch(value) else None


def answer_for(day, secret):
    """Secret-keyed permutation per cycle: no repeats inside a cycle, unpredictable from git."""
    index = (day - EPOCH).days
    cycle, position = divmod(index, len(WORDS))
    seed = hmac.new(secret, f"word-cycle:{cycle}".encode(), hashlib.sha256).digest()
    order = list(WORDS)
    random.Random(seed).shuffle(order)
    return order[position]


def evaluate(guess, answer):
    """Two-pass marks: g = right place, y = elsewhere (respecting counts), b = absent."""
    marks = ["b"] * LENGTH
    remaining = {}
    for index, (letter, target) in enumerate(zip(guess, answer, strict=True)):
        if letter == target:
            marks[index] = "g"
        else:
            remaining[target] = remaining.get(target, 0) + 1
    for index, letter in enumerate(guess):
        if marks[index] != "g" and remaining.get(letter, 0) > 0:
            marks[index] = "y"
            remaining[letter] -= 1
    return "".join(marks)


def grid(guesses, answer):
    return "\n".join("".join(MARK_EMOJI[m] for m in evaluate(g, answer)) for g in guesses)


def points_for(solved, attempts):
    return 2 * (MAX_GUESSES + 1 - attempts) if solved else 0
