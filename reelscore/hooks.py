"""Matched opening comparisons with fixed capture ages and explicit source eligibility."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from datetime import timedelta
import hashlib
import json
import re
from statistics import median

from .momentum import _read, unique_fields
from .prospective import _instant
from .text import hook_features

FIRST = ("video_id", "account", "platform", "format", "topic", "posted", "at24",
         "seconds", "style", "opening", "traffic24", "views24", "starts", "held3",
         "completed", "reach", "nonfollowers", "shares", "saves")
LAST = ("video_id", "at168", "traffic168", "views168")
FEATURES = ("style", "question", "specific", "stakes", "second_person", "setup_opener")
TRAFFIC = {"organic", "paid", "mixed", "unknown"}
TOLERANCE = timedelta(minutes=30)
FIELDS = ("held3_pp", "completion_pp", "nonfollower_pp", "shares_per_1000",
          "saves_per_1000", "views24", "added_views", "tripled_pp")


def numeric(value, required=True):
    if not required and value == "":
        return None
    if not re.fullmatch(r"[0-9]{1,15}", value):
        raise ValueError("use nonnegative whole counts")
    return int(value)


def traffic(value):
    if (value or "unknown") not in TRAFFIC:
        raise ValueError("traffic must be organic, paid, mixed or unknown")
    return value or "unknown"


def check_rows(rows, columns):
    ids = set()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != set(columns) or
                any(not isinstance(v, str) or v.strip() != v for v in row.values())):
            raise ValueError("missing, extra or untrimmed field")
        if not row["video_id"] or row["video_id"] in ids:
            raise ValueError("blank or repeated video ID")
        ids.add(row["video_id"])


def capture(row, field, hours):
    start = _instant(row["posted"])
    if abs(_instant(row[field]) - start - timedelta(hours=hours)) > TOLERANCE:
        raise ValueError(f"{field} outside ±30 minutes of the required age")
    return start


def checks(row):
    when = capture(row, "at24", 24)
    if not all(row[k] for k in ("account", "topic", "format", "platform")):
        raise ValueError("missing matching key")
    seconds = numeric(row["seconds"])
    if not 3 <= seconds <= 60:
        raise ValueError("duration must be 3–60 seconds")
    numeric(row["views24"])
    counts = {k: numeric(row[k], False) for k in FIRST[FIRST.index("starts"):]}
    for metric, base in [("held3", "starts"), ("completed", "starts"),
                         ("completed", "held3"), ("nonfollowers", "reach")]:
        m, n = counts[metric], counts[base]
        if m is not None and n is not None and m > n:
            raise ValueError(f"{metric} exceeds {base}")
    return when, seconds


def arm(row, feature, test, control):
    if feature == "style":
        return 1 if row["style"] == test else 0 if row["style"] == control else None
    if row["opening"]:
        return int(hook_features(row["opening"])["hook_"+feature])
    return None


def choose_pairs(edges, version):
    """Start with the original ordering, then recover lost matches by alternating paths."""
    neighbors = defaultdict(list)
    left, right = {}, {}
    for _, _, i, j in sorted(edges):
        neighbors[i].append(j)
        if i not in left and j not in right:
            left[i], right[j] = j, i
    if version == 1:
        return list(left.items())
    # No recursion and no outcome data. Replace edges only when cardinality increases.
    while True:
        queue = deque(i for i in neighbors if i not in left)
        parent = {}
        while queue:
            i = queue.popleft()
            for j in neighbors[i]:
                if j in parent:
                    continue
                parent[j] = i
                if j in right:
                    queue.append(right[j])
                    continue
                while j is not None:
                    i = parent[j]
                    previous = left.get(i)
                    left[i], right[j] = j, i
                    j = previous
                break
            else:
                continue
            break
        else:
            return list(left.items())


def freeze(rows, split, feature="style", test=None, control=None, *, version=2):
    """Match on pre-outcome information only. No view counts in the distance."""
    if type(version) is not int or version not in (1,2):
        raise ValueError("unknown matching version")
    if feature not in FEATURES or not rows:
        raise ValueError("a known opening feature and early rows are required")
    if feature == "style":
        if not test or not control or test == control or test.strip() != test or control.strip() != control:
            raise ValueError("choose two distinct style labels with --test and --control")
    elif test is not None or control is not None:
        raise ValueError("custom labels require --feature style")
    cutoff = _instant(split)
    check_rows(rows, FIRST)
    if len({r["platform"] for r in rows}) != 1:
        raise ValueError("use one platform and count definition per comparison")
    grouped, excluded, sources = defaultdict(lambda: ([], [])), Counter(), Counter()
    for row in rows:
        when, seconds = checks(row)
        source = traffic(row["traffic24"])
        sources[source] += 1
        a = arm(row, feature, test, control)
        if source != "organic":
            excluded[source] += 1
        elif a is None:
            excluded["unlabeled_or_other"] += 1
        elif when < cutoff and cutoff-when <= timedelta(days=7)+TOLERANCE:
            excluded["boundary"] += 1
        else:
            period = "early" if when < cutoff else "later"
            key = (period, row["platform"], row["account"], row["format"], row["topic"])
            grouped[key][a].append((when, seconds, row["video_id"]))
    pairs = []
    for key, (controls, challengers) in sorted(grouped.items()):
        edges = [(abs(t-u), abs(l-d), i, j) for t, l, i in challengers
                 for u, d, j in controls if abs(t-u) <= timedelta(days=7) and abs(l-d) <= 2]
        selected = choose_pairs(edges, version)
        for i, j in selected:
            pairs.append(dict(period=key[0], test=i, control=j))
        excluded["unmatched"] += len(controls)+len(challengers)-2*len(selected)
    return dict(version=version, split=split, feature=feature, test=test, control=control,
                inputs=sorted(rows, key=lambda r: r["video_id"]), traffic24=dict(sources),
                excluded=dict(excluded), pairs=pairs)


def rate(row, part, denominator, multiplier):
    n, d = numeric(row[part], False), numeric(row[denominator], False)
    if n is None or d is None or d < 100:
        return None
    return multiplier*n/d


def metrics(row, end):
    early = int(row["views24"])
    usable = end is not None and traffic(end["traffic168"]) == "organic"
    final = int(end["views168"]) if usable else None
    return dict(held3_pp=rate(row, "held3", "starts", 100),
                completion_pp=rate(row, "completed", "starts", 100),
                nonfollower_pp=rate(row, "nonfollowers", "reach", 100),
                shares_per_1000=rate(row, "shares", "reach", 1000),
                saves_per_1000=rate(row, "saves", "reach", 1000),
                views24=early, added_views=final-early if usable else None,
                tripled_pp=100*int(final >= 3*early) if usable and early >= 100 else None)


def describe(values):
    grouped = defaultdict(list)
    for account, delta in values:
        grouped[account].append(delta)
    point = median(median(items) for items in grouped.values()) if grouped else None
    return dict(pairs=len(values), accounts=len(grouped),
                typical_gap=None if point is None else round(point, 4),
                supported=len(values) >= 10 and len(grouped) >= 3)


def summarize(pairs, early, later):
    values, observations = defaultdict(list), []
    for pair in pairs:
        x, y = pair["test"], pair["control"]
        a, b = metrics(early[x], later.get(x)), metrics(early[y], later.get(y))
        account = (early[x]["platform"], early[x]["account"])
        delta = {}
        for k in FIELDS:
            if a[k] is None or b[k] is None:
                continue
            values[k].append((account, a[k]-b[k]))
            delta[k] = round(a[k]-b[k], 4)
        observations.append(dict(test=x, control=y, gaps=delta))
    summary = {k: describe(values[k]) for k in FIELDS}
    valid = values["added_views"]
    unknown = len(pairs)-len(valid)
    wins = sum(v > 0 for _, v in valid)
    losses = sum(v < 0 for _, v in valid)
    lower, upper = wins-losses-unknown, wins-losses+unknown
    status = "insufficient support"
    if summary["added_views"]["supported"]:
        status = "unresolved"
        if lower > 0 and summary["added_views"]["typical_gap"] > 0:
            status = "test leads on later views"
        if upper < 0 and summary["added_views"]["typical_gap"] < 0:
            status = "control leads on later views"
    return dict(matched=len(pairs), complete=len(valid), unresolved=unknown,
                test_wins=wins, control_wins=losses, ties=len(valid)-wins-losses,
                net_win_bounds=[lower, upper], status=status,
                metrics=summary, comparisons=observations)


def assess(plan, outcomes):
    early = {r["video_id"]: r for r in plan["inputs"]}
    check_rows(outcomes, LAST)
    end = {}
    for row in outcomes:
        key = row["video_id"]
        if key not in early:
            raise ValueError("follow-up for an unknown ID")
        capture(dict(row, posted=early[key]["posted"]), "at168", 168)
        traffic(row["traffic168"])
        numeric(row["views168"])
        end[key] = row
    sources = Counter(traffic(end[i]["traffic168"]) if i in end else "missing"
                      for p in plan["pairs"] for i in [p["test"], p["control"]])
    windows = {k: summarize([p for p in plan["pairs"] if p["period"] == k], early, end)
               for k in ("early", "later")}
    test, control = plan["test"] or plan["feature"]+" present", plan["control"] or plan["feature"]+" absent"
    a, b = windows["early"], windows["later"]
    message = "Keep collecting complete organic pairs before changing the opening."
    if b["status"] not in ("insufficient support", "unresolved"):
        message = "The periods disagree or the earlier evidence is weak. Retest in a fresh block."
        if b["status"] == a["status"]:
            choice = test if b["status"].startswith("test") else control
            message = f"Prioritize {choice} in a randomized opening test. The association may reflect distribution."
    held = b["metrics"]["held3_pp"]
    if b["status"].startswith("control") and held["supported"] and held["typical_gap"] > 0:
        message = "The test held more starts at three seconds but lost on later growth. Try delivering the promised payoff earlier."
    return dict(test=test, control=control, split=plan["split"], inputs=len(early),
                traffic24=plan["traffic24"], excluded=plan["excluded"],
                matched_traffic168=dict(sources), windows=windows, next_test=message)


def command(a):
    if a.action == "freeze":
        plan = freeze(_read(a.early, FIRST), a.split, a.feature, a.test, a.control)
        raw = json.dumps(plan, sort_keys=True, indent=2, allow_nan=False).encode()
        with a.out.open("xb") as stream:
            stream.write(raw)
        return dict(sha256=hashlib.sha256(raw).hexdigest(), pairs=len(plan["pairs"]),
                    excluded=plan["excluded"])
    raw = a.plan.read_bytes()
    if hashlib.sha256(raw).hexdigest() != a.sha256:
        raise ValueError("plan digest does not match the original receipt")
    plan = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(plan, dict) or not isinstance(plan.get("inputs"), list):
        raise ValueError("expected a frozen plan")
    rebuilt = freeze(plan["inputs"], plan["split"], plan["feature"], plan["test"], plan["control"], version=plan.get("version"))
    if rebuilt != plan:
        raise ValueError("recorded pairings do not match the original rule")
    result = assess(rebuilt, _read(a.later, LAST))
    result["demo"] = all(r["video_id"].startswith("fiction-") for r in rebuilt["inputs"])
    if a.html:
        from .hookreport import render
        with a.html.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(render(result))
    return result
