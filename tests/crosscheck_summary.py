"""Print which output fields disagree between the two implementations, over the random cases."""
from collections import Counter

from crosscheck_cases import make_case
from test_crosscheck import N_RANDOM, compare

counts, example = Counter(), {}
for i in range(N_RANDOM):
    for path, a, b in compare(make_case(i)):
        key = tuple(p if isinstance(p, str) else "#" for p in path)
        counts[key] += 1
        example.setdefault(key, (i, path, a, b))
for key, n in counts.most_common():
    print(n, key, "e.g.", example[key])
