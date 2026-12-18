# Call recording script (for you to record)

**Fictional, for demonstration only.** Record this as an audio file and save it as
`call_recording.mp3` (or `.m4a`/`.wav`). Keep it to about 60 to 90 seconds. Two voices.

- **Who:** complainant Rahul Verma (R) calls the police helpline 112 (operator O).
- **When (in the story):** about 10:20 PM, 10/12/2026.
- **Language:** Hindi with English words mixed in, as people normally speak.

---

**O:** 112 emergency, बताइए क्या समस्या है?

**R:** Hello, मेरा नाम राहुल वर्मा है। मेरी bike चोरी हो गई है, Market Road, Sector 18 पे।

**O:** कौन सी गाड़ी है? नंबर बताइए।

**R:** Hero Splendor, काले रंग की। नंबर है UP16 AB 4521।

**O:** आपने गाड़ी कितने बजे खड़ी की थी?

**R:** लगभग नौ बजे, Sharma General Store के बाहर। Steering lock लगाया था।
मैं सवा दस बजे वापस आया तो bike नहीं थी।

**O:** किसी ने कुछ देखा?

**R:** पता नहीं। पर वहाँ पास में petrol pump है, उसका camera शायद सड़क की तरफ है।

**O:** ठीक है, आपका मोबाइल नंबर?

**R:** 98765 43210।

**O:** PCR vehicle भेज रहे हैं। आप Sector 20 थाने जाकर FIR दर्ज करवा दीजिए।

**R:** Thank you.

---

**What the app should extract:** call time ~10:20 PM; bike parked ~9:00 PM ("लगभग नौ बजे");
returned ~10:15 PM ("सवा दस बजे"); vehicle UP16 AB 4521; phone 98765 43210; a second mention of
the petrol pump camera (which is never uploaded, so it shows up as a gap).
