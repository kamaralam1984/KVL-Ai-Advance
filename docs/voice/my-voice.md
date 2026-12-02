# My voice: recording your own voice (Voice Studio → My voice)

1. **Voice Studio → My voice → New voice project.**
2. **Consent:**
   1. Enter your name and press **Show my consent statement**.
   2. Open the microphone and record the statement, including the 6-digit code.
   3. Tick all four confirmations and save.
   - You can only record **your own** voice.
3. **Recording studio:** read each line naturally, the way you speak on a call.
   - Keys: **R** to record or stop, **Enter** to save, **← →** to move between lines.
   - After each save, the server shows length, peak, level, noise and SNR, with **pass / warn / fail**. Retake anything that fails.
4. **Aim for 120 or more usable lines** (about 12–15 min). More lines give a more natural voice.
5. **Download training dataset** gives you a zip (wavs, metadata.csv, consent.json).
6. **3 · Train & install**:
   1. Download the KVL training notebook.
   2. On Kaggle (free GPU, about 30 h a week), turn on the GPU and Internet, add the dataset zip, then _Save & Run All_.
   3. Download `kvl-voice-model-*.zip` and upload it with **Install my voice**.
   4. Press **Create a voice profile with my voice**, then bind that profile to your agent.

   Details: `services/tts/training/README.md`.

## Tips

- Use a quiet room with no fan or AC, and the same room and mic every time.
- Keep 15–20 cm from the mic, and keep the peak out of the red LEDs.
- Leave a short pause before and after each line.
- Prefer a USB microphone or a headset to a laptop's built-in mic.

## Revoking

**Revoke & delete recordings** deletes every recording at once.
