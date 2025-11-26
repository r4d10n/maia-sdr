# Cursor and SNR Meter - Quick Start Guide

## What You Can Do

✨ **Place two cursors on the waterfall to measure Signal-to-Noise Ratio (SNR)**

## 30-Second Tutorial

1. **Open your browser's console** (F12 or Ctrl+Shift+J)
2. **Press 'A'** → Console shows: "Cursor A placement mode on"
3. **Click on waterfall** at signal start → "Cursor A placed at X.XX MHz"
4. **Press 'B'** → Console shows: "Cursor B placement mode on"
5. **Click on waterfall** at signal end → "Cursor B placed at X.XX MHz"
6. **Press 'S'** → Console shows SNR measurement!

## Keyboard Shortcuts

| Key | What It Does |
|-----|--------------|
| **A** | Toggle Cursor A placement (press, then click waterfall) |
| **B** | Toggle Cursor B placement (press, then click waterfall) |
| **C** | Clear both cursors |
| **S** | Show SNR measurement in console |

## What You'll See

### In Console After Pressing 'S':
```
SNR: 25.3 dB | Signal: -45.2 dB | Noise: -70.5 dB | BW: 100.000 kHz | Bins: 410
Freq range: 2400.123456 - 2450.789012 MHz
```

### On Waterfall:
- **Yellow vertical lines** show where you placed cursors A and B
- **Semi-transparent yellow line** follows your mouse (hover cursor)

## Tips

💡 **Best Results**: Place cursors to bracket your signal, with clear noise floor on both sides

💡 **Precision**: Zoom in (mouse wheel) for more precise cursor placement

💡 **Reposition**: Just press A or B again and click to move a cursor

💡 **Start Over**: Press C to clear everything and start fresh

## That's It!

For more details, see:
- **CURSOR_SNR_USAGE.md** - Complete user guide
- **CURSOR_IMPLEMENTATION.md** - Technical documentation
- **CURSOR_SUMMARY.md** - Implementation overview

## Common Questions

**Q: I don't see yellow lines?**
A: Make sure you clicked after pressing A or B. Check console for "Cursor X placed" message.

**Q: SNR calculation says "place both cursors"?**
A: You need to place both Cursor A AND Cursor B before pressing S.

**Q: Can I measure multiple signals?**
A: Currently one pair of cursors at a time. Reposition them for different signals.

**Q: Where's the UI panel?**
A: Currently console-based. UI panel coming in future update.

## Need Help?

1. Open browser console (F12)
2. Watch for cursor placement messages
3. Check that both cursors are placed before SNR calculation
4. Try pressing C to clear and start over

Enjoy your SNR measurements! 📊
