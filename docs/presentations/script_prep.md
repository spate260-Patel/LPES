## Before you press Record (Shreel's machine)

**Terminal** (font 18–20 pt, window maximised). Pre-run demo 2, because each command takes about 50 seconds:

```bash
ssh <asurite>@login.sol.rc.asu.edu
cd ~/lpes/mightehr && git checkout main && git pull
export PS1='$ '                      # short prompt, hides your username
PY=~/.conda/envs/mightehr/bin/python
clear
$PY src/evaluate.py --mode faithful | head -7
$PY src/evaluate.py --mode leakfree | head -7
```

Leave that output on screen. For demo 3, have this command ready to paste (it is typed live):

```bash
grep -oE 'PASS functional invariance|"max_change": [0-9.]+|[0-9]+/[0-9]+ checks passed' logs/combined_graph_v3/v3_validate_2676055.out
```

Expected output: `PASS functional invariance`, then `"max_change": 0.0` four times, then `44/44 checks passed`.

**Browser** (zoom 125–150%, bookmarks bar hidden). Open two tabs, in this order:
1. https://github.com/spate260-Patel/LPES#repository-layout
2. https://github.com/spate260-Patel/LPES/blob/main/src/combined_graph_v3/validate_v3.py#L213-L229

**PowerPoint:** `LPES_Final_Demo_2026-12-09.pptx`, slide 1, ready for Slide Show. Turn notifications off and close email and chat.

**Patient-data rule:** type only the commands above. Never open or print anything under `processed/`, `results/` or the raw datasets.

## Screens at a glance

| Time | Screen |
|---|---|
| 0:00–1:39 | PPTX slides 1–4 |
| 1:39–2:03 | GitHub tab 1 (README layout) |
| 2:03–2:17 | Terminal (evaluate.py output already there) |
| 2:17–2:43 | PPTX slide 6 |
| 2:43–2:50 | PPTX slide 7 |
| 2:50–2:56 | Terminal (paste the grep command, press Enter) |
| 2:56–3:10 | GitHub tab 2 (validate_v3.py) |
| 3:10–4:57 | PPTX slides 8–11 |
