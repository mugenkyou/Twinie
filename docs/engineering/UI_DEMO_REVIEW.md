# Demo UI review

## Judge's first impression

Twinie answers a useful question: whether changing a factory input would change an outcome. The app exposes the full evidence trail, explicit assumptions, abstentions, graph uncertainty, and replayable records. A standalone landing page now explains the built-in synthetic dataset before the workspace appears: 5,000 ordered rows, two controller targets, five measured conditions, and a binary failure flag. Visitors can inspect the first 120 real sample rows in an interactive temperature chart. **Enter analysis portal** leads to Overview, where the guided sample route begins.

## Before and after

| Moment | Before | Now | Why it helps |
| --- | --- | --- | --- |
| First screen | Dashboard metrics and a technical next-step prompt led the page. | A standalone landing page describes the eight fields in the synthetic sample and its causal question. An interactive chart shows actual sample observations. The portal sidebar appears only after entry. | A judge can state what the data contains, inspect it, and then enter the analysis. |
| Starting a demo | The visitor had to open Telemetry, find sample data, then find Investigate. | **Load sample and investigate** opens the main flow with the sample dataset. | Fewer navigation decisions during a timed presentation. |
| Investigation form | The three selectors and scientific confirmations appeared with little orientation. | A guide defines treatment and outcome; **Use example question** fills only those two selectors. | The intended input and outcome are clear without implying that assumptions were verified. |
| Scientific limits | The prototype and synthetic labels were visible, but the effect/abstention split was less prominent at entry. | The landing screen previews both a qualified estimate and an explained abstention, and states that the sample is synthetic. | The judge understands that refusal is an intended result, not a broken demo. |

The prior investigation screen is [01_investigation_entry.png](../screenshots/01_investigation_entry.png). The updated screens are [00_welcome.png](../screenshots/00_welcome.png), [00_sample_explorer.png](../screenshots/00_sample_explorer.png), [10_demo_overview_after.png](../screenshots/10_demo_overview_after.png), and [11_demo_investigate_after.png](../screenshots/11_demo_investigate_after.png).

## Suggested presenter route

1. Explain the sample's settings, measurements, and failure flag on the landing page, then click **Enter analysis portal**.
2. On **Overview**, say the example question aloud.
3. Click **Load sample and investigate**, then **Use example question**.
4. Explain and confirm only the assumptions that hold for the sample; run the investigation.
5. Review the router's rationale before accepting it. Show the stage trace, then point to the graph's unresolved edges and the estimate or abstention reason.
6. Open the saved investigation to show the recorded assumptions and reproducible result.

## Further UI opportunities

1. Put a one-sentence conclusion above the detailed result on every outcome path, including abstentions, with the decisive reason and next action. The result screens already have rich detail, but judges need a quick spoken takeaway.
2. Add short hover or inline definitions for PAG, identification, adjustment set, and bootstrap where they first appear. Keep the scientific terms in the detailed views.
3. Offer a presenter view or short demo checklist that highlights the current stage without hiding the underlying evidence. This would help a timed walkthrough across the ten navigation destinations.

## Verification

The frontend production build and 35 unit tests pass. The real-browser `demo-entry.spec.ts` test passes against the API and checks that the sample loads, the example question is filled, and no assumption is selected automatically. This review checks UI clarity and flow; it does not change or revalidate the causal methods.
