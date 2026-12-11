# LPES final demo: script and screen directions

Planned length **about 4:57** (hard limit 5:00). 706 spoken words, about 4:31 at a normal pace; the rest is time to switch screens. Read it aloud once with a timer; if you run long, cut words rather than speak faster.

Order: **Shreel** (intro) → **Jay** (data) → **Daksh** (what we built, 3 live demos, v2, readmission) → **Shreel** (new hospitals) → **Naimish** (completed / in progress).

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

## Script, line by line

### 0:00–0:15 · Shreel · slide 1

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 1 (title) | Hi everyone, we are team LPES: I'm Shreel, with Jay, Daksh and Naimish. |
| 2 | PPTX slide 1 | Our project is the Living Patient Evidence Summary. |
| 3 | PPTX slide 1 | We build graph models over health records that use only information available at prediction time. |

### 0:15–0:47 · Shreel · slide 2

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 2 (left: the five source boxes) | A patient's record is spread across diagnoses, procedures, prescriptions, lab tests and many visits. |
| 2 | PPTX slide 2 (middle and right: graph and four task boxes) | Graph models join all of this and predict four things: death at the next admission, readmission, length of stay, and needed drugs. |
| 3 | PPTX slide 2 (red 'The catch' box) | But if future or test information reaches a prediction, scores look better than they really are. And doctors could end up trusting a model that only works on paper. |
| 4 | PPTX slide 2 | Our question: how good are these models once that is impossible? |
| 5 | PPTX slide 2 | Jay will start with our data. |

### 0:47–1:20 · Jay · slide 3

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 3 (dataset table) | Thanks, Shreel. We got credentialed access to four datasets from three countries. |
| 2 | PPTX slide 3 (table rows, top to bottom) | MIMIC-IV, our main one, has over half a million Boston admissions. MIMIC-III is the same hospital a decade earlier, INSPIRE a surgical hospital in Seoul, and HiRID a Swiss ICU. |
| 3 | PPTX slide 3 (right: 'ICD to CCS' card) | We mapped all their codes to shared categories, so a diagnosis or a lab test means the same thing everywhere. |
| 4 | PPTX slide 3 (right: '80 / 10 / 10' card) | And we split by patient, so no one is in both training and test. |
| 5 | PPTX slide 3 | Daksh will show what we built. |

### 1:20–1:39 · Daksh · slide 4

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 4 (step 1) | Thanks, Jay. First, we rebuilt the state-of-the-art model, MiGHT-EHR, and matched the paper's cohort and graph exactly. |
| 2 | PPTX slide 4 (steps 2 to 5) | Then we audited it for leaks, built an improved leak-free model, v2, and finally one graph over all four datasets. |
| 3 | PPTX slide 4 (dark folder boxes at the bottom) | Each step is one folder in our public repository. |

### 1:39–2:03 · Daksh · slide 5

| # | Show on screen | Say |
|---|---|---|
| 1 | SWITCH to GitHub tab 1: github.com/spate260-Patel/LPES#repository-layout | This is our public repository; the README's layout table maps the whole project. |
| 2 | GitHub: scroll slowly down the layout table | The step scripts and train.py are the replication, and src/newmodel is v2 with its baselines. |
| 3 | GitHub: keep scrolling the table | combined_graph_v3 and combined_train_v3 are the four-dataset graph and training, and experiments/readmission_v3 is my readmission study. |
| 4 | GitHub: click results_summary, wait 2 seconds, press Back | results_summary holds only aggregate results; patient data stays on ASU's cluster. |

### 2:03–2:43 · Daksh · slide 6

| # | Show on screen | Say |
|---|---|---|
| 1 | SWITCH to terminal (the two evaluate.py outputs are already on screen) | Now our main finding. This script scores the saved test predictions. |
| 2 | Terminal: point the mouse at the row 'ours (faithful)' | Under the paper's protocol, our faithful copy gets mortality AUROC 90 and AUPR 29. |
| 3 | Terminal: point the mouse at the row 'ours (leakfree)' | The same model without the leaks gets 77 and 8.4. |
| 4 | SWITCH to PPTX slide 6 (bar chart) | Over all four tasks, mean AUROC falls from 84.7, exactly the paper's number, to 78.4. |
| 5 | PPTX slide 6 (six red leak cards) | We found six leaks, including the visit's own drugs, a path to future admissions, a visit-level split, and choosing the checkpoint on the test set. So the protocol, as described, lets a model match the published numbers through leakage alone. |

### 2:43–3:10 · Daksh · slide 7

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 7 (three cutoff boxes at the bottom left) | For the four-dataset graph, each task sees the graph only up to its own prediction time. |
| 2 | SWITCH to terminal: type the grep command and press Enter | Before training, 44 automated checks must pass, and all of them do. |
| 3 | SWITCH to GitHub tab 2: validate_v3.py#L213-L229 (highlighted lines) | The strongest is this code: we scramble every future visit and hidden feature, then run the model again. |
| 4 | GitHub tab 2 (stay) | No prediction moved: the maximum change was zero. |

### 3:10–3:39 · Daksh · slide 8

| # | Show on screen | Say |
|---|---|---|
| 1 | SWITCH to PPTX slide 8 (bar chart) | On this honest baseline, v2 adds lab values, visit history and cleaned drug labels, reaching 81.5 mean AUROC over three seeds. |
| 2 | PPTX slide 8 (right: 'Labs' card) | Ablations show the gain comes from patient information, mostly the labs. In other words, knowing more about the patient matters more than a fancier architecture. |
| 3 | PPTX slide 8 (bars: MLP, GraphSAGE, GAT) | A model with no graph, given the same inputs, ties v2, and so do standard GNNs. The graph mainly helps drug recommendation. |

### 3:39–4:04 · Daksh · slide 9

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 9 (right: '67.3 to 71.4' card) | Readmission was our weakest task, so I added an adapter that gives its head discharge information. AUROC rises from 67.3 to 71.4. |
| 2 | PPTX slide 9 (chart: red bars falling to zero on the right) | But the label explains why: it counts 15 days from admission, so a stay of 15 days or more can never be positive. |
| 3 | PPTX slide 9 (right: '+0.6' card) | On a clinical 30-day label from discharge, the gain is only 0.6. |
| 4 | PPTX slide 9 | Shreel will cover new hospitals. |

### 4:04–4:27 · Shreel · slide 10

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 10 (bar chart) | Thanks, Daksh. We tested on hospitals the model never saw, without retraining. |
| 2 | PPTX slide 10 (MIMIC-III and INSPIRE bars, then 'Why INSPIRE drops' card) | v2 keeps 77.4 mean AUROC on MIMIC-III but drops to 65.3 on INSPIRE, where most quick readmissions are planned eye surgeries. |
| 3 | PPTX slide 10 (dark card at the bottom right) | Finally, one five-task model on the combined graph, tested once, ties v2 on MIMIC-IV mortality, 0.808 versus 0.802, but ranks drugs worse. |
| 4 | PPTX slide 10 | Naimish will wrap up. |

### 4:27–4:57 · Naimish · slide 11

| # | Show on screen | Say |
|---|---|---|
| 1 | PPTX slide 11 (green 'Completed' column) | Thanks, Shreel. Completed: the replication, the leakage audit, v2 with ablations and baselines, new-hospital tests, the readmission study and the four-dataset model. |
| 2 | PPTX slide 11 (orange 'In progress' column) | In progress: the test read for protocol v3, extra seeds for some baselines, and a separate drug head. |
| 3 | PPTX slide 11 (grey 'Not built' column) | Not built: symptoms from clinical notes and event-level timestamps. |
| 4 | PPTX slide 11 (dark lesson bar) | Our lesson: check the protocol before the model. We hope this helps make future comparisons more trustworthy. The code is at github.com/spate260-Patel/LPES. Thank you. |

## After recording

1. Play it back: audio clear for all four speakers, terminal text readable, under 5:00.
2. In the zoom.us web portal, go to **Recordings**, then **Share** on this recording. Allow anyone with the link to view (not ASU-only), turn the passcode on, and copy the link and passcode.
3. Open the link in an incognito window to check it works.
4. Create `2026FallC_CSE 576_LPES Final Demo.txt` containing:
   ```
   GitHub repository: https://github.com/spate260-Patel/LPES
   Zoom recording: <link>
   Passcode: <passcode>
   ```
5. One member uploads it to **M3: Project Demo Submission**. Due 9 Dec, 11:59 PM Arizona time.
