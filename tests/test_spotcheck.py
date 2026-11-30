import json

from bench import spotcheck


def test_prompt_and_agreement(tmp_path):
    for cid, v in [("Q01", "맞음"), ("Q02", "틀림"), ("Q03", "부분")]:
        (tmp_path / f"{cid}.strict.in.md").write_text(f"<question>{cid}</question>", encoding="utf-8")
        (tmp_path / f"{cid}.strict.out.txt").write_text(json.dumps({"verdict": v, "why": "."}), encoding="utf-8")
    assert spotcheck.make(tmp_path, n=3).exists()
    key = json.loads((tmp_path / "spotcheck_key.json").read_text(encoding="utf-8"))
    assert {k["ours"] for k in key} == {"맞음", "틀림", "부분"}
    pasted = "\n".join(f"| {k['no']} | {k['ours'] if k['no'] != 1 else '틀림'} | x |" for k in key)
    r = spotcheck.agreement(tmp_path, pasted)
    assert r["answered"] == 3 and r["same"] == (2 if key[0]["ours"] != "틀림" else 3)
