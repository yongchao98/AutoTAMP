"""How well do the authors' rule-based syntax checks agree with a real parser?

Formulas in pre-order are generated at random, then damaged by one deletion, insertion,
or swap. The reference verdict is a recursive-descent parse of the list.
"""
import collections
import random

import openai_func

UNARY = ("finally", "globally", "globally [0,5]", "negation")
BINARY = ("and", "or", "until", "imply")


def generate(rng, depth):
    if depth == 0 or rng.random() < 0.2:
        return [rng.choice(("enter", "not_enter")) + "(room%d)" % rng.randint(1, 8)]
    if rng.random() < 0.35:
        return [rng.choice(UNARY)] + generate(rng, depth - 1)
    return [rng.choice(BINARY)] + generate(rng, depth - 1) + generate(rng, depth - 1)


def well_formed(tokens):
    def rec(i):
        if i >= len(tokens):
            return None
        if tokens[i] in UNARY:
            return rec(i + 1)
        if tokens[i] in BINARY:
            j = rec(i + 1)
            return None if j is None else rec(j)
        return i + 1
    return rec(0) == len(tokens)


def damage(rng, tokens):
    tokens = list(tokens)
    i = rng.randrange(len(tokens))
    kind = rng.choice(("delete", "insert", "swap"))
    if kind == "delete" and len(tokens) > 1:
        tokens.pop(i)
    elif kind == "insert":
        tokens.insert(i, rng.choice(UNARY + BINARY + ("enter(room1)",)))
    else:
        j = rng.randrange(len(tokens))
        tokens[i], tokens[j] = tokens[j], tokens[i]
    return tokens


def main():
    rng = random.Random(0)
    table = {"check_syntactic_correct": collections.Counter(),
             "check_syntactic_correct_inverse_order": collections.Counter()}
    example = {}
    for n in range(20000):
        tokens = generate(rng, 4)
        if n % 2:
            tokens = damage(rng, tokens)
        truth = well_formed(tokens)
        for name, counter in table.items():
            verdict = getattr(openai_func, name)(tokens) == "correct"
            counter[(truth, verdict)] += 1
            if truth != verdict and len(tokens) < len(example.get((name, truth), [0] * 99)):
                example[(name, truth)] = tokens
    for name, counter in table.items():
        print("[syntax]", name)
        for (truth, verdict), k in sorted(counter.items()):
            print("   well formed %-5s judged correct %-5s: %5d" % (truth, verdict, k))
    for key, tokens in example.items():
        print("[syntax] shortest wrong verdict", key, tokens)


if __name__ == "__main__":
    main()
