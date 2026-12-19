# CCTV clip: what it shows and how it was made

**Fictional, for demonstration only.** `cctv_market_road.mp4` stands in for footage from the Gupta
Electronics camera on Market Road, which the inspection report says was requested. It is **not** footage
of the theft: it shows a dark motorcycle passing at 21:42, a possible sighting for the officer to assess.

## How it was made
`make_cctv_clip.py` builds it from a stock clip (`raw/raw_cctv.mp4`, not in git): a fixed overhead night
shot of a busy market lane. The first 2 s are cut, then a 4:3 crop scaled to 1280x960, a mild CCTV look
(less colour, lower contrast, grain, 25 fps), no audio, and a burned-in DVR clock plus `CAM 02 GUPTA
ELECTRONICS`. The clock runs from `10-12-2026 21:42:02` to `21:42:17`.

## What is visible (times are the on-screen clock)
| On-screen clock | What happens |
|---|---|
| 21:42:02 | Busy lane with lit vegetable and snack stalls, many pedestrians, a white scooter near the camera. A dark motorcycle with one rider appears at the top. |
| 21:42:05 | The motorcycle is mid-frame, moving slowly towards the camera. Rider: dark jacket, black helmet, face not visible. |
| 21:42:07 | The motorcycle is in the lower part of the frame, heading right. |
| 21:42:09 | It leaves the frame at the bottom right. |
| 21:42:17 | Clip ends. Pedestrians only. |

No registration plate is readable. The motorcycle's frame and wheels are dark; a white panel with a red
edge is visible at its front.

## Rules
- The app describes people only by appearance ("person in dark jacket and black helmet") and never
  identifies anyone.

## Why this matters for the demo
- Witness 1 (Amit Sharma): a man in a dark jacket and helmet rode the bike away at **around 9:10 PM**.
- Witness 2 (shopkeeper): the bike was still parked when he closed at **9:30 PM**.
- CCTV: a dark motorcycle with a rider in a dark jacket and helmet passes at **21:42 (9:42 PM)**. Whether it
  is the stolen motorcycle is an inference for the officer, not a fact.

The officer can also test the **clock-offset** feature: if the DVR clock is later found to run 2 minutes
fast, set the file's offset to `-120` seconds and the timeline moves the sighting to 21:40:05.
