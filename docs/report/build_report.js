// Builds docs/AdShield_FYP2_Report.docx from the saved metrics and figures.
// Every number in the Results section is read from backend/ml/results/metrics.json,
// so the report can never drift from the model that ships.
//   node docs/report/build_report.js
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, Table, TableRow, TableCell, WidthType,
  ShadingType, AlignmentType, ImageRun, LevelFormat, PageBreak, TableOfContents, Footer, PageNumber,
  BorderStyle,
} = require("docx");

const ROOT = path.resolve(__dirname, "..", "..");
const M = JSON.parse(fs.readFileSync(path.join(ROOT, "backend/ml/results/metrics.json")));
const FIG = path.join(ROOT, "backend/ml/results/figures");
const REPRO_FILE = path.join(ROOT, "docs/evidence/reproducibility.json");
const REPRO = fs.existsSync(REPRO_FILE) ? JSON.parse(fs.readFileSync(REPRO_FILE)) : null;

const pct = (v, d = 1) => (v * 100).toFixed(d) + "%";
const num = (v) => v.toLocaleString("en-US");
const X = M.models.xgboost, LR = M.models.logistic_regression, F1 = M.models.fyp1_heuristic,
  RB = M.models.design_rubric, XD = M.models.xgboost_as_deployed;
const D = M.diagnostics || {};

// ---------- helpers ----------
const FONT = "Arial";
const P = (text, opts = {}) => new Paragraph({
  spacing: { after: 120, line: 276 }, ...opts,
  children: (Array.isArray(text) ? text : [text]).map((t) => (typeof t === "string" ? new TextRun(t) : t)),
});
const B = (t) => new TextRun({ text: t, bold: true });
const I = (t) => new TextRun({ text: t, italics: true });
const C = (t) => new TextRun({ text: t, font: "Consolas", size: 20 });
const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const BUL = (text, level = 0) => new Paragraph({
  numbering: { reference: "bullets", level }, spacing: { after: 60, line: 276 },
  children: (Array.isArray(text) ? text : [text]).map((t) => (typeof t === "string" ? new TextRun(t) : t)),
});
let numInstance = 0;
const newList = () => { numInstance += 1; };
const NUM = (text) => new Paragraph({
  numbering: { reference: "numbers", level: 0, instance: numInstance }, spacing: { after: 60, line: 276 },
  children: (Array.isArray(text) ? text : [text]).map((t) => (typeof t === "string" ? new TextRun(t) : t)),
});
const CAP = (t) => new Paragraph({ spacing: { before: 60, after: 200 }, alignment: AlignmentType.CENTER,
  children: [new TextRun({ text: t, italics: true, size: 18, color: "555555" })] });

const CONTENT_W = 9026; // A4 width minus 1" margins, DXA
const border = { style: BorderStyle.SINGLE, size: 4, color: "BFBFBF" };
const borders = { top: border, bottom: border, left: border, right: border };
function table(header, rows, widths) {
  const total = widths.reduce((a, b) => a + b, 0);
  const w = widths.map((x) => Math.round((x / total) * CONTENT_W));
  w[w.length - 1] += CONTENT_W - w.reduce((a, b) => a + b, 0);
  const cell = (t, i, head) => new TableCell({
    borders, width: { size: w[i], type: WidthType.DXA },
    shading: head ? { fill: "DCE8F7", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: [new Paragraph({ children: [new TextRun({ text: String(t), bold: head, size: 19 })] })],
  });
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA }, columnWidths: w,
    rows: [new TableRow({ tableHeader: true, children: header.map((h, i) => cell(h, i, true)) }),
      ...rows.map((r) => new TableRow({ children: r.map((t, i) => cell(t, i, false)) }))],
  });
}
function image(file, wPx, hPx, widthIn = 6.0) {
  const w = Math.round(widthIn * 96), h = Math.round((widthIn * 96 * hPx) / wPx);
  return new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120 },
    children: [new ImageRun({ type: "png", data: fs.readFileSync(path.join(FIG, file)),
      transformation: { width: w, height: h }, altText: { title: file, description: file, name: file } })] });
}
function pngSize(file) {
  const b = fs.readFileSync(path.join(FIG, file));
  return [b.readUInt32BE(16), b.readUInt32BE(20)];
}
const fig = (file, widthIn) => { const [w, h] = pngSize(file); return image(file, w, h, widthIn); };

// ---------- content ----------
const c = [];

// Title page
c.push(new Paragraph({ spacing: { before: 2400, after: 200 }, alignment: AlignmentType.CENTER,
  children: [new TextRun({ text: "AdShield AI", bold: true, size: 56, font: FONT })] }));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 400 },
  children: [new TextRun({ text: "Click-Fraud Detection for Small Online Stores", size: 32 })] }));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
  children: [new TextRun({ text: "Final Year Project II (FYP2) Report", size: 28, bold: true })] }));
c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 1200 },
  children: [new TextRun({ text: "University of Karachi", size: 24 })] }));
for (const line of ["Team members: [names and roll numbers]", "Supervisor: [name]", "Submitted: December 2026"]) {
  c.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 }, children: [new TextRun({ text: line, size: 22 })] }));
}
c.push(new Paragraph({ children: [new PageBreak()] }));

c.push(new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("Contents")] }));
c.push(new TableOfContents("Contents", { hyperlink: true, headingStyleRange: "1-2" }));
c.push(P(I("Right-click the table and choose Update Field if page numbers are missing.")));
c.push(new Paragraph({ children: [new PageBreak()] }));

// Abstract
c.push(H1("Abstract"));
c.push(P("FYP1 delivered AdShield AI as a deployed, rule-based click-fraud detector: an invisible honeypot trap that confirms non-rendering bots, heuristic thresholds for suspicious traffic, a live dashboard and IP blocking. FYP2 adds a trained machine-learning risk score, automatic exclusion of confirmed bots from Google Ads and Meta campaigns, a security-hardening pass prompted by the FYP1 evaluation, and a set of zero-cost operational features (WhatsApp/Telegram alerts, a weekly PDF report, a live attack map and device fingerprinting)."));
c.push(P(["No store owner shared real traffic data during the project, so the model was trained and evaluated on a ", B("1,000,000-session synthetic dataset"), ". This is disclosed throughout. On the synthetic test month, the XGBoost model flags ", B(pct(X.honeypot.detection_rate_any_flag)), " of honeypot-confirmed bots, against ", pct(F1.honeypot.detection_rate_any_flag), " for the FYP1 heuristic, while wrongly flagging ", pct(X.honeypot.false_flag_rate_on_legit_any), " of legit sessions against ", pct(F1.honeypot.false_flag_rate_on_legit_any), ". These figures show that the pipeline works on the simulated threat model; they are not a measurement on real store traffic."]));

// 1 Introduction
c.push(H1("1. Introduction"));
c.push(P("Small online stores pay for every click on their ads, and a share of those clicks comes from bots and click farms. FYP1 showed that a honeypot can confirm the simplest bots with certainty, but it cannot see bots that render pages like a browser, and its heuristic thresholds were placeholders. FYP2 had four objectives, taken from PRD.md:"));
newList();
c.push(NUM("Train a classical ML classifier on session-level behaviour, using the honeypot as the only ground truth (weak supervision), and show whether it beats the FYP1 heuristic."));
c.push(NUM("Integrate the model into the existing Flask backend and dashboard as an additional signal, without replacing FYP1's labels."));
c.push(NUM("Push honeypot-confirmed bot IPs to the store's Google Ads and Meta ad accounts."));
c.push(NUM("Fix the security weaknesses raised at the FYP1 evaluation (X-Forwarded-For spoofing, the public site_id trust anchor, missing rate limits) and verify each fix with a real attack."));
c.push(P("At the team's request, four zero-cost features were added on top (Section 8). Everything in FYP2 is additive: FYP1's tables, endpoints, honeypot logic and dashboard keep working unchanged, and the whole FYP1 test suite still passes."));

// 2 Data
c.push(H1("2. Data"));
c.push(H2("2.1 Why the data is synthetic"));
c.push(P("Phase 0 planned to collect real sessions from participating store owners, either by installing the FYP1 tracker or by sharing GA4/Clarity exports. No store data arrived in time. Training on nothing was not an option, and the public TalkingData dataset is mobile app-install traffic with a different schema, so it was only suitable for prototyping. The team therefore generated a synthetic dataset that follows the FYP2 data schema (Design.md §4) and the threat model in the PRD."));
c.push(P(["The data is ", B("not real store data"), " and is never described as such. Every row carries data_origin = \"synthetic\", all IP addresses are taken from reserved documentation ranges, and a datasheet describes how it was generated. This is logged as a deviation from Phase 0 in Memory.md (Rules.md #1)."]));
c.push(H2("2.2 How it was generated"));
c.push(P("A simulator generates stores, visitors and sessions from June to November 2026 with six actor types: real humans, click-farm humans, simple scripted bots, headless-browser bots, ad-click bots and sophisticated bots that imitate human behaviour. Each actor has its own distributions for timing, scrolling, pointer movement, clicks, device, traffic source, IP type and repeat visits. Bots that do not render the page can trigger the honeypot; sophisticated bots usually avoid it."));
c.push(P("Each session is then labelled exactly as the real system would label it: bot only if the honeypot fired, otherwise by the Design.md §2 heuristic rubric. The simulator's true actor type is kept in a separate column that is never used for training, which gives a second, independent check that only synthetic data allows."));
c.push(P(["At the team's request the training file is class-balanced: about 2.4 million sessions were simulated, then 250,000 per label were sampled (", num(M.rows), " rows in total). The natural mix of the simulator is roughly 74% legit, 20% suspicious, 3% probable bot and 3% bot; Section 3.6 explains how the deployed model corrects for the balanced training mix."]));
c.push(H2("2.3 Splits"));
c.push(P("Sessions are split by time so the model is always tested on a later month than it was trained on, as it would be in production:"));
const sp = M.split;
c.push(table(["Split", "Period", "Sessions", "legit / suspicious / probable bot / bot"], [
  ["Train", "Jun–Sep 2026", num(sp.train.rows), ["legit", "suspicious", "probable_bot", "bot"].map((k) => num(sp.train.label_counts[k])).join(" / ")],
  ["Validation", "Oct 2026", num(sp.validation.rows), ["legit", "suspicious", "probable_bot", "bot"].map((k) => num(sp.validation.label_counts[k])).join(" / ")],
  ["Test", "Nov 2026", num(sp.test.rows), ["legit", "suspicious", "probable_bot", "bot"].map((k) => num(sp.test.label_counts[k])).join(" / ")],
], [1.2, 1.4, 1.2, 3.2]));
c.push(CAP("Table 1. Time-based split of the synthetic dataset."));

// 3 Methodology
c.push(H1("3. Methodology"));
c.push(H2("3.1 Labelling by weak supervision"));
c.push(P("Real fraud labels are not available for website traffic. Following Design.md §2, only one source counts as ground truth: an FYP1 honeypot hit, which no human can trigger because the trap is invisible and off-screen. Every other label is inferred from a rubric of heuristic flags (very short sessions, no scrolling, datacenter IP, many sessions from one IP, suspicious user agent, timezone mismatch and others)."));
c.push(table(["Label", "Source", "Trust"], [
  ["bot", "Honeypot hit (FYP1)", "Ground truth"],
  ["probable_bot", "Rubric: several strong flags", "Inferred"],
  ["suspicious", "Rubric: one or two flags", "Inferred"],
  ["legit", "No flags and no honeypot hit", "Inferred"],
], [1.4, 3, 1.4]));
c.push(CAP("Table 2. Label sources. The distinction is kept everywhere in code, data and this report (Rules.md #3)."));
c.push(P(["Design.md §2.3 asks for a manual spot-check of 50–100 inferred labels. A fixed random sample of 100 sessions (40 suspicious, 40 probable bot, 10 legit and 10 bot as controls) is prepared in docs/labeling/spot_check_sample_100.csv. ", B("The review itself has to be done by a team member"), " and its result added here. On synthetic data a high agreement rate is expected, because the simulator and the rubric share assumptions."]));
c.push(H2("3.2 Features"));
c.push(P(["The model uses ", String(M.n_features), " features computed by one function (vectorize in backend/app/ml/features.py). The live backend calls the same function, so training and serving cannot drift apart. The groups are:"]));
c.push(BUL("Behaviour: session duration, event span, pages, clicks, click rate, first-click delay, click-interval mean and variability, scroll depth, pointer moves and straightness, rage and dead clicks, quick back-navigation, JavaScript errors, whether JavaScript ran at all."));
c.push(BUL("Device and browser: device category, browser and OS (from the corrected user-agent parser), screen size, language."));
c.push(BUL("Traffic source: medium (paid, organic, social, direct), referrer kind, gclid/fbclid present, landing-page type."));
c.push(BUL("IP intelligence: whether the IP is in a known datacenter range (AWS ranges plus any configured), and causal per-IP history over the previous hour and 24 hours (how many sessions, their average duration, scroll and pages, and how many were very short). History only looks backwards in time, offline in pandas and live in SQL, and a test checks that both give the same values."));
c.push(H2("3.3 Leakage controls"));
c.push(P("Some columns would let a model score well for the wrong reason, so they are never features: the label itself, the label source, the honeypot outcome, the rubric flags and their count, the simulator's actor type, ids, and honeypot_present. The last one deserves a note: in the balanced file, sessions where the trap was present are mostly bots by construction of the sampling, so a model using it would learn the sampling rather than behaviour. Excluding it lowered the headline numbers, and the lower numbers are the ones reported."));
c.push(H2("3.4 Models"));
c.push(BUL([B("FYP1 heuristic (baseline). "), "The production FYP1 rule: more than 8 clicks, or more than 5 pages within 10 seconds."]));
c.push(BUL([B("Logistic regression (baseline). "), "Median imputation with missing-value indicators, standard scaling, multinomial logistic regression."]));
c.push(BUL([B("XGBoost. "), "Gradient-boosted trees, as recommended in Design.md §3 for tabular data at this scale. Three settings were compared on the validation month only; the best by macro-F1 was kept, with early stopping on validation loss. The test month was read once, for the final numbers."]));
const tune = M.xgb_tuning_on_validation.map((r) => [`depth ${r.params.max_depth}, lr ${r.params.learning_rate}, min child ${r.params.min_child_weight}`, String(r.best_iteration + 1), r.val_macro_f1.toFixed(4), pct(r.val_honeypot_detection_any)]);
c.push(table(["XGBoost setting", "Trees", "Validation macro-F1", "Validation honeypot detection"], tune, [3, 1, 1.6, 2]));
c.push(CAP(`Table 3. Model selection on the validation month. Chosen: depth ${X.params.max_depth}, learning rate ${X.params.learning_rate}, ${X.n_trees} trees.`));
c.push(H2("3.5 Evaluation protocol"));
c.push(P("Following Design.md §2.4 and Rules.md #7, the primary evaluation uses only the labels that are not estimates:"));
c.push(BUL([B("Honeypot detection rate: "), "of all honeypot-confirmed bots in the test month, the share the model flags (suspicious or worse)."]));
c.push(BUL([B("False-flag rate on legit: "), "of sessions with no rubric flags at all, the share the model flags."]));
c.push(BUL([B("Clean-subset accuracy: "), "accuracy on those two groups together, the most trustworthy subset of the data."]));
c.push(P("Weak-label metrics (4-class accuracy, macro-F1, per-class precision/recall/F1) are reported second. They are partly circular, because the model is partly learning the rubric that produced the labels. Because the data is synthetic, a third view is possible: detection against the simulator's true actor type, including bots that the honeypot missed."));
c.push(H2("3.6 Serving and prior-shift correction"));
c.push(P("The model is trained on balanced classes, but real traffic is mostly legit. Using balanced-data probabilities directly would flag far too many real visitors. The backend therefore rescales the model's probabilities from the training class shares to the natural class shares (prior-shift correction) before choosing a tier: legit = low risk, suspicious = medium, probable bot or bot = high. The risk score shown on the dashboard is 100 × (P(bot) + P(probable bot) + ½ P(suspicious)), with the three features that pushed the score up most (from XGBoost's per-feature contributions)."));
c.push(H2("3.7 Reproducibility"));
c.push(P("The team required the model to give the same accuracy every time the project runs. Training uses one fixed seed (20261215) for Python, NumPy, scikit-learn and XGBoost, a fixed thread count, time-based splits with no shuffling, pinned library versions and Python 3.13, and records the dataset's SHA-256 and a hash of every test prediction. The deployed application loads the saved model file and never retrains at start-up, so its predictions are identical on every restart."));

// 4 Results
c.push(H1("4. Results"));
c.push(P(I("All results are on the synthetic test month (November 2026) unless stated otherwise.")));
c.push(H2("4.1 Honeypot-first comparison"));
const hrow = (name, m) => [name, pct(m.honeypot.detection_rate_any_flag), pct(m.honeypot.false_flag_rate_on_legit_any, m.honeypot.false_flag_rate_on_legit_any < 0.01 ? 2 : 1), pct(m.honeypot.clean_subset_accuracy_any_flag), m.honeypot.roc_auc_clean_subset ? m.honeypot.roc_auc_clean_subset.toFixed(3) : "n/a"];
c.push(table(["Model", "Honeypot bots flagged", "Legit wrongly flagged", "Clean-subset accuracy", "ROC-AUC (clean subset)"], [
  hrow("FYP1 heuristic", F1), hrow("Logistic regression", LR), hrow("XGBoost", X), hrow("XGBoost as deployed (prior-corrected)", XD),
], [2.6, 1.5, 1.5, 1.5, 1.4]));
c.push(CAP(`Table 4. Primary evaluation on ${num(X.honeypot.n_honeypot_bots)} honeypot-confirmed bots and the zero-flag legit sessions of the test month.`));
c.push(fig("fig1_honeypot_comparison.png", 6.2));
c.push(CAP("Figure 1. FYP1 heuristic vs logistic regression vs XGBoost on the honeypot-first metrics."));
c.push(P([`XGBoost flags ${pct(X.honeypot.detection_rate_any_flag)} of confirmed bots, about twice the FYP1 heuristic's ${pct(F1.honeypot.detection_rate_any_flag)}, and wrongly flags ${pct(X.honeypot.false_flag_rate_on_legit_any)} of legit sessions instead of ${pct(F1.honeypot.false_flag_rate_on_legit_any)}. Logistic regression is close behind (${pct(LR.honeypot.detection_rate_any_flag)} / ${pct(LR.honeypot.false_flag_rate_on_legit_any)}), which shows that most of the gain comes from the features, not from model complexity. `, B("The ML layer adds clear value over the FYP1 heuristic on this data.")]));
c.push(P(`As deployed, with the prior-shift correction, the model is deliberately more cautious: it flags ${pct(XD.honeypot.detection_rate_any_flag)} of confirmed bots but wrongly flags only ${pct(XD.honeypot.false_flag_rate_on_legit_any, 2)} of legit sessions, and its high tier is ${pct(XD.honeypot.precision_high_vs_botlike_at_natural_rate)} precise at the natural traffic mix (against ${pct(X.honeypot.precision_high_vs_botlike_at_natural_rate)} without correction). For a store owner a false alarm on a real customer costs more than a missed scripted bot that the honeypot will usually catch anyway, so the cautious setting is the one that ships.`));
c.push(H2("4.2 Weak-label metrics"));
const wrow = (name, m) => [name, pct(m.weak_labels.accuracy_4class), m.weak_labels.macro_f1_4class.toFixed(3), pct(m.weak_labels.accuracy_3tier), pct(m.weak_labels.accuracy_fraud_vs_genuine), m.weak_labels.f1_fraud_vs_genuine.toFixed(3)];
c.push(table(["Model", "4-class accuracy", "Macro-F1", "3-tier accuracy", "Fraud vs genuine accuracy", "Fraud vs genuine F1"], [
  wrow("FYP1 heuristic", F1), wrow("Logistic regression", LR), wrow("XGBoost", X), wrow("XGBoost as deployed", XD),
], [2.4, 1.3, 1.1, 1.2, 1.5, 1.3]));
c.push(CAP("Table 5. Agreement with the weak labels. 3-tier merges probable bot and bot; fraud vs genuine merges them against legit and suspicious."));
const pc = X.weak_labels.per_class;
c.push(table(["Class (XGBoost)", "Precision", "Recall", "F1", "Support"],
  ["legit", "suspicious", "probable_bot", "bot"].map((k) => [k, pc[k].precision.toFixed(3), pc[k].recall.toFixed(3), pc[k].f1.toFixed(3), num(pc[k].support)]),
  [2, 1.2, 1.2, 1.2, 1.2]));
c.push(CAP("Table 6. Per-class precision, recall and F1 for XGBoost on the test month."));
c.push(fig("fig2_confusion_matrix.png", 4.6));
c.push(CAP("Figure 2. Row-normalised confusion matrix (XGBoost)."));
c.push(P("The weakest class is bot. That is expected and is a property of the labels, not only of the model: the honeypot outcome depends on whether the trap happened to be present on the page and whether the bot followed it, which is not visible in behaviour. A bot that behaves exactly like a probable bot can be labelled either way, so no behaviour-based model can separate those two classes perfectly."));
c.push(H2("4.3 The 85% accuracy target"));
c.push(P("The team asked for at least 85% accuracy. It was approached only through genuine improvements (better features such as per-IP history and datacenter ranges, a corrected user-agent parser, model selection on validation data) and never by tuning on the test month or by putting the leaky honeypot_present column back."));
const ho = D.held_out_stores || {}, ce = D.ceiling_with_leaked_rubric_flags || {};
c.push(table(["Measure", "Result", "85% met?"], [
  ["Honeypot-confirmed bots flagged", pct(X.honeypot.detection_rate_any_flag), "Yes"],
  ["Clean-subset accuracy (confirmed bots vs zero-flag legit)", pct(X.honeypot.clean_subset_accuracy_any_flag), "Yes"],
  ["Accuracy against the simulator's true actor (human vs non-human)", pct(X.synthetic_truth.accuracy_vs_true_actor_any), X.synthetic_truth.accuracy_vs_true_actor_any >= 0.85 ? "Yes" : "No (just below)"],
  ["Fraud vs genuine accuracy, two held-out stores", ho.accuracy_fraud_vs_genuine ? pct(ho.accuracy_fraud_vs_genuine) : "n/a", ho.accuracy_fraud_vs_genuine >= 0.85 ? "Yes" : "No"],
  ["Fraud vs genuine accuracy, test month", pct(X.weak_labels.accuracy_fraud_vs_genuine), "No"],
  ["4-class accuracy against weak labels", pct(X.weak_labels.accuracy_4class), "No (ceiling below 85%)"],
], [4.2, 1.2, 1.6]));
c.push(CAP("Table 7. Where the 85% target is and is not met (XGBoost, before prior correction)."));
c.push(P(["To check whether 85% 4-class accuracy is reachable at all, a diagnostic model was given the rubric's own flags as extra inputs, which is information no honest model should have. Even then it reaches only ", B(ce.accuracy_4class ? pct(ce.accuracy_4class) : "n/a"), " 4-class accuracy and ", ce.accuracy_fraud_vs_genuine ? pct(ce.accuracy_fraud_vs_genuine) : "n/a", " fraud-vs-genuine accuracy. So 85% 4-class accuracy is not achievable on these labels without leaking the answer, and reporting it would be misleading. The honest summary: the 85% target is met on the measures that use ground truth, and not met on 4-class weak-label accuracy, whose ceiling is below 85%."]));
c.push(H2("4.4 Generalisation to unseen stores"));
c.push(P(ho.rows ? `A second model was trained without two whole stores (${num(ho.rows)} sessions) and tested on them. It flagged ${pct(ho.honeypot_detection_rate_any_flag)} of their honeypot-confirmed bots, wrongly flagged ${pct(ho.false_flag_rate_on_legit_any)} of their legit sessions, and reached ${pct(ho.accuracy_4class)} 4-class and ${pct(ho.accuracy_fraud_vs_genuine)} fraud-vs-genuine accuracy, close to the main results. The model is not just memorising store-specific patterns.` : "Held-out-store diagnostic not run."));
c.push(H2("4.5 Detection by true actor type (synthetic only)"));
const st = X.synthetic_truth;
c.push(fig("fig4_detection_by_actor.png", 5.8));
c.push(CAP("Figure 3. Share of sessions flagged by XGBoost, by the simulator's true actor type."));
c.push(P(`Because the simulator knows who generated each session, it is possible to measure what real data never allows: the model flags ${pct(st.recall_nonhuman_any)} of all non-human sessions and ${pct(st.recall_bots_missed_by_honeypot_any)} of the bots that the honeypot missed, which is the main reason to add ML on top of the honeypot. It also flags ${pct(st.false_flag_rate_true_humans_any)} of real humans as at least suspicious, though only ${pct(st.false_flag_rate_true_humans_high, 2)} as high risk. Sophisticated bots that imitate humans are mostly missed (${pct(st.per_actor.sophisticated_bot.flag_any)} flagged), and click-farm humans are hard by nature (${pct(st.per_actor.click_farm_human.flag_any)}). These are the honest limits of behaviour-based detection.`));
c.push(H2("4.6 What the model relies on"));
c.push(fig("fig3_feature_importance.png", 5.6));
c.push(CAP("Figure 4. Top 15 XGBoost features by share of total gain."));
const fi = M.feature_importance_gain.slice(0, 5).map((d) => `${d.feature} (${pct(d.share)})`).join(", ");
c.push(P(`The most useful features are ${fi}. Datacenter IPs and repeated sessions from one IP dominate, followed by behavioural signals such as JavaScript errors and scroll depth. On real data the balance may differ; the ranking describes this simulator's assumptions as much as real bots.`));
c.push(H2("4.7 Reproducibility evidence"));
if (REPRO) {
  c.push(P(`Training was run twice from scratch on the same dataset (SHA-256 ${REPRO.dataset_sha256.slice(0, 16)}…). ${REPRO.identical ? "Both runs produced identical metrics (only the recorded wall-clock timings differ) and identical test predictions" : "The runs differed"} (prediction hash ${REPRO.run1_predictions_sha256.slice(0, 16)}… in both runs), and the same model version ${REPRO.model_version}. ${REPRO.identical_model_file ? "The saved model files are also byte-identical." : ""} The comparison is stored in docs/evidence/reproducibility.txt.`));
} else {
  c.push(P("See docs/evidence/reproducibility.txt."));
}

// 5 Integration
c.push(H1("5. Backend and Dashboard Integration"));
c.push(P("The model runs inside the existing Flask backend (Phase 4). It is an additional signal: FYP1's legit/suspicious/bot label, the honeypot and the heuristic are unchanged, and a scoring error can never break FYP1's tracking (each score is written in its own database savepoint, and failures are logged and skipped)."));
c.push(BUL("The tracker (embed.js) now also sends a behaviour summary a few seconds after load and when the tab is hidden: scroll depth, pointer movement, click timing, rage/dead clicks, JavaScript errors, screen, language and traffic source. Values are clamped on the server because they come from untrusted browsers."));
c.push(BUL("Every pageview, click and summary re-scores the session. The score, tier, probabilities and top three reasons are stored in a new ml_scores table and pushed to the dashboard over the existing Socket.IO connection."));
c.push(BUL("Dashboard additions: a risk badge on each live traffic row, an \"ML high risk\" summary card, and an ML risk panel listing the riskiest sessions with their reasons and the model's version and test metrics. The panel states that the model was trained on synthetic data."));
c.push(P("This was verified end-to-end over real HTTP against gunicorn: a human-like iPhone session scored low, and a burst of 12 scripted sessions from one address all scored medium with the reasons \"many sessions from this IP\" and \"session duration\" (docs/evidence/ml_end_to_end.txt). Deployment to Render and Vercel is the team's step; the code is ready (docs/DEPLOY.md)."));

// 6 Ad platforms
c.push(H1("6. Ad Platform Integration"));
c.push(P(["Only honeypot-confirmed detections are ever sent to an ad platform. ML-flagged sessions never are, because a false positive there would cost a store real customers (Rules.md #3). This is enforced in code and covered by tests."]));
c.push(BUL([B("Google Ads. "), "Each store connects its account with OAuth. A confirmed bot IP is added as a negative IP-block criterion to the campaigns the owner chose, through the Google Ads REST API (campaignCriteria:mutate, API v26, partial-failure mode). Google allows up to 500 excluded IPs per campaign."]));
c.push(BUL([B("Meta. "), "Meta's Marketing API has no IP-exclusion feature, so a literal IP exclusion is impossible (deviation, Section 12). Instead each confirmed bot is sent to the store's Pixel as a Conversions API event (AdShieldInvalidTraffic, with the IP address and user agent, which Meta accepts unhashed). A Website Custom Audience built from that event is added to the chosen ad sets' excluded audiences, so Meta stops showing ads to the people/devices it matches."]));
c.push(BUL([B("Safety. "), "OAuth tokens are stored encrypted (Fernet) and are never returned by the API. Every attempt, successful or not, is written to an audit log (ad_exclusion_attempts) with a redacted request and response, shown on the dashboard. Three modes: mock (default, no network), sandbox (Google Ads test account, Meta test events) and live."]));
c.push(P(["Phase 5's completion criterion is a real exclusion visible in each platform's own interface. That requires a Google Ads developer token, a test or real ad account and a Meta app, which the team has to register (docs/DEPLOY.md §4–5). ", B("Phase 5 is therefore built and tested with mocked platform responses, but not yet proven against real accounts.")]));

// 7 Security
c.push(H1("7. Security Hardening"));
c.push(P("The FYP1 evaluator asked whether someone who obtains a store's tracking snippet or site_id could access or damage that store's data. Investigation showed that no data can be read without the owner's login, but a real vulnerability existed: the public endpoints trusted the client-supplied X-Forwarded-For header. Every fix below was verified with a real attack before and after, as Rules.md #9 requires. Raw outputs are in docs/evidence/."));
c.push(table(["#", "Finding", "Severity", "Status"], [
  ["1", "Client IP taken from the first X-Forwarded-For value, so anyone could get an innocent IP auto-blocked", "High", "Fixed, verified with a real spoofing attack"],
  ["2", "Design §7.2's \"last hop\" fix assumes one proxy; Render is behind Cloudflare (two hops)", "High", "Fixed with a right-to-left walk over trusted proxies"],
  ["3", "No rate limiting on public ingestion or login", "Medium", "Fixed (per IP and per site)"],
  ["4", "Plaintext site_id was the only trust anchor", "Medium", "Mitigated with signed, IP-bound, expiring tokens"],
  ["5", "FYP1 .gitignore saved as UTF-16, so .env and venv were committed", "High", "Fixed; history clean-up left to the team"],
  ["6", "Default SECRET_KEY/JWT secret would allow forged logins if used in production", "Critical if it happened", "Production now refuses to start with weak secrets"],
  ["7", "Malformed input caused HTTP 500 errors", "Low", "Fixed: validation, 400 responses"],
  ["8", "No request size limit", "Low", "Fixed: 64 KB"],
  ["9", "HTTPS assumed, no security headers", "Low", "Fixed: redirect, HSTS, nosniff, no-store"],
  ["10", "20 known advisories in Python packages, 9 in npm packages", "Medium", "Fixed by upgrading; both scans now report 0"],
], [0.4, 4.2, 1.3, 2.4]));
c.push(CAP("Table 8. Security findings and their status (full detail in docs/SECURITY.md)."));
c.push(H2("7.1 X-Forwarded-For spoofing"));
c.push(P("Attack: send a honeypot hit for a store with the header X-Forwarded-For: 203.0.113.10 (an innocent victim). The proxy appends the attacker's real address, so the server sees \"203.0.113.10, 198.51.100.66\". Against the unmodified FYP1 code running on a real server, the victim 203.0.113.10 was auto-blocked. After the fix, the same request blocked 198.51.100.66, the attacker's own address."));
c.push(P("The fix starts from the TCP peer and walks the header from right to left, skipping addresses that belong to trusted proxies (private ranges where Render's load balancer lives, Cloudflare's published ranges, and any configured extra ranges), and returns the first untrusted address. A direct connection ignores the header completely. This gives the same answer as Design.md §7.2 with one proxy and the right answer with two."));
c.push(H2("7.2 The site_id trust anchor"));
c.push(P("The site_id has to stay public, because it is in every store's page source (Rules.md #10). The documented decision is to add short-lived signed ingestion tokens: when the page loads, the tracker asks for a token that is an HMAC over the site, a hash of the visitor's IP and an expiry time. Every event must carry it, and it is only valid from the IP it was issued to. An attacker can then only ever create data attributed to their own IP, and can no longer frame someone else. The rollout mode is soft (tokens checked and recorded, requests still accepted) so that browsers with a cached old snippet keep working; switching to enforce is a one-line setting. Unsigned honeypot hits in enforce mode are still logged but never become detections, which keeps FYP1's LOGGED-vs-DETECTED separation."));
c.push(H2("7.3 Rate limiting, dependencies and transport"));
c.push(P("Rate limits are keyed on the corrected client IP, so they cannot be dodged with a forged header, plus a per-site key: /api/event 120 per minute per IP and 3,000 per site; /api/honeypot 10 per IP and 300 per site; login and signup 10 per IP. A flood test returned 200 for the first 10 honeypot posts and 429 afterwards. pip-audit found 20 advisories and npm audit 9; after upgrades both report none, and the full test suite passes on the new versions. In production, HTTP is redirected to HTTPS and HSTS is sent."));

// 8 Zero cost
c.push(H1("8. Zero-Cost Additions"));
c.push(P("At the team's request, four features were added under one constraint: they must cost nothing to run."));
c.push(table(["Feature", "How", "Cost"], [
  ["WhatsApp / Telegram attack alerts", "The backend detects spikes per store (default: 5 honeypot bots or 20 high-risk sessions in 10 minutes, then a 30-minute cooldown) and posts to a self-hosted n8n workflow, which sends WhatsApp via CallMeBot or Telegram via the Bot API", "Free (n8n Community Edition self-hosted; CallMeBot and Telegram free)"],
  ["Weekly PDF fraud report", "The backend renders a PDF (ReportLab); an n8n schedule downloads it every Monday and emails it through Gmail SMTP", "Free (Gmail app password)"],
  ["Live attack map", "Visitor IPs are located with the MaxMind GeoLite2 database and shown on a Leaflet + OpenStreetMap map, updated live over Socket.IO; red = bot, green = legit", "Free (GeoLite2 free licence, OSM tiles)"],
  ["Device fingerprinting", "FingerprintJS open-source v3 (MIT) in the tracker; the visitor id is stored only as a salted hash, used for unique-visitor counts and to block a honeypot-confirmed device alongside its IP", "Free (open source, not the paid Pro product)"],
], [1.6, 4.4, 2]));
c.push(CAP("Table 9. Zero-cost additions. Setup guides: integrations/n8n/README.md and docs/DEPLOY.md."));
c.push(P("Two honest caveats. CallMeBot is an unofficial personal service with no guarantee of delivery, which is why Telegram is offered as the reliable channel (the official WhatsApp Business API charges per conversation). Device fingerprints can collide between identical devices, so device blocking applies only to honeypot-confirmed devices and can be switched off."));

// 9 Testing
c.push(H1("9. Testing"));
c.push(P("The backend has 102 automated tests (pytest), all passing with the final model: the original FYP1 suite unchanged, plus FYP2 tests for the spoofing fix (before and after, several proxy layouts), rate limits, tokens, input validation, security headers, production secret checks, the user-agent fix, feature extraction (live SQL history equals the offline pandas computation), model scoring and its failure safety, ad-platform mock and request-format tests, honeypot-only triggering, the audit log, alerts and cooldown, the attack map, device blocking and the weekly PDF. The frontend builds without errors and passes lint. Real-server checks are recorded in docs/evidence/."));

// 10 Does / does not
c.push(H1("10. What FYP2 Does and Does Not Solve"));
c.push(BUL("It does catch many more simulated bots than FYP1, including most bots that never trigger the honeypot, while flagging fewer legit visitors."));
c.push(BUL("It does not catch every sophisticated bot. Bots that imitate human scrolling, timing and pointer movement from residential IPs are mostly missed, as Section 4.5 shows."));
c.push(BUL("It does not prove real-world accuracy. All model numbers come from synthetic data; the model must be retrained and re-evaluated on real store traffic before its numbers can be quoted as real performance."));
c.push(BUL("It does stop the X-Forwarded-For framing attack and limits fake-event floods. It does not make public tracking endpoints impossible to abuse: anyone can still send events from IPs they control."));
c.push(BUL("It does exclude confirmed bot IPs from Google Ads and confirmed bots from Meta audiences once accounts are connected. It does not recover money already spent, and Meta's audience matching is not an exact IP block."));

// 11 Limitations
c.push(H1("11. Limitations"));
c.push(BUL("Synthetic data: the simulator encodes the team's assumptions about bots and humans; a model trained on it inherits them."));
c.push(BUL("Weak labels: apart from honeypot hits, labels are estimates, and weak-label metrics are partly circular."));
c.push(BUL("The manual label spot-check, deployment, and real Google Ads/Meta evidence are still to be completed by the team."));
c.push(BUL("The datacenter-IP list covers AWS ranges plus configured ranges, not every hosting provider."));
c.push(BUL("The backend runs one worker; rate-limit counters and Socket.IO rooms are in memory (Redis would be needed to scale out)."));
c.push(BUL("Requests rejected by the rate limiter are not stored in the database, by design, so a flood does not fill it."));
c.push(BUL("Schema changes use db.create_all() without migrations, as in FYP1; FYP2 only adds tables, so existing data is safe."));

// 12 Deviations
c.push(H1("12. Deviations from the Plan"));
c.push(P("Each deviation below is also logged in Memory.md, as Rules.md #1 requires."));
c.push(table(["Planned", "What was done", "Why"], [
  ["Train on real store data (Phase 0–1)", "Trained on a 1M-session synthetic dataset, disclosed everywhere", "No store data was received"],
  ["Natural class mix", "Balanced training file (250k per label) with prior-shift correction when serving", "Team request; correction keeps live false alarms low"],
  ["Meta IP exclusion", "Conversions API event + excluded Website Custom Audience", "Meta's API has no IP exclusion"],
  ["XFF: trust the last hop (Design §7.2)", "Right-to-left walk over trusted proxy ranges", "Render sits behind Cloudflare, two hops"],
  ["Real-account Phase 5 test", "Mock and sandbox modes, setup guide", "No developer token or ad accounts yet"],
  ["FYP1 user-agent parser", "Fixed iOS reported as macOS, Android as Linux", "Bug found while building features"],
  ["(Not in plan)", "WhatsApp/Telegram alerts, weekly PDF, attack map, FingerprintJS", "Added at the team's request, all zero-cost"],
], [2.2, 3.2, 2.4]));
c.push(CAP("Table 10. Deviations."));

// 13 Remaining
c.push(H1("13. Remaining Work for the Team"));
newList();
c.push(NUM("Check the FYP1 secrets and repository history (docs/DEPLOY.md §0), then deploy the FYP2 build to Render and Vercel."));
c.push(NUM("Do the 100-session manual label spot-check and add the result to Section 3.1."));
c.push(NUM("Register a Google Ads developer token and test account and a Meta app; capture screenshots of an exclusion in each platform for Phase 5."));
c.push(NUM("Optionally set up the free MaxMind key and n8n for the map, alerts and weekly report."));
c.push(NUM("Keep the Phase 0 outreach going; when real data arrives, retrain with python -m ml.train and replace the synthetic results."));
c.push(NUM("Fill in the team names and supervisor on the title page and update the table of contents."));

// Appendix
c.push(H1("Appendix A. Running and Reproducing"));
c.push(P([B("Backend: "), C("cd backend; pip install -r requirements.txt; python run.py")]));
c.push(P([B("Frontend: "), C("cd frontend; npm install; npm run dev")]));
c.push(P([B("Tests: "), C("cd backend; pip install -r requirements-ml.txt; python -m pytest -q")]));
c.push(P([B("Retrain (about 15 minutes, 4 cores): "), C("python -m ml.train --data <dataset.parquet>")]));
c.push(P([B("Figures: "), C("python -m ml.figures"), "   ", B("This report: "), C("node docs/report/build_report.js")]));
c.push(P(`Model version shipped: xgb-${M.feature_version}-${M.dataset_sha256.slice(0, 8)}-s${M.reproducibility.seed}. Libraries: XGBoost ${M.reproducibility.xgboost}, scikit-learn ${M.reproducibility.scikit_learn}, pandas ${M.reproducibility.pandas}, NumPy ${M.reproducibility.numpy}.`));

// ---------- document ----------
const doc = new Document({
  creator: "AdShield AI team", title: "AdShield AI FYP2 Report",
  styles: {
    default: { document: { run: { font: FONT, size: 22 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 32, bold: true, color: "1F3864" }, paragraph: { spacing: { before: 360, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 26, bold: true, color: "2E5597" }, paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [
    { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
    { reference: "numbers", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
  ] },
  features: { updateFields: true },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ children: ["AdShield AI FYP2 Report – page ", PageNumber.CURRENT], size: 16, color: "777777" })] })] }) },
    children: c,
  }],
});
const out = path.join(ROOT, "docs/AdShield_FYP2_Report.docx");
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(out, buf); console.log("wrote", out); });
