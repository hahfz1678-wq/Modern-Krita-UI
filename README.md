# Modern Krita UI

A lightweight, native-first visual skin and per-theme accent customizer for [Krita](https://krita.org/).

Modern Krita UI rounds sharp corners (buttons, sliders, dropdowns, popup menus, and tabs) and applies a flat, clean look while preserving Krita's native workspace layout, widget proportions, and font metrics.

---

## Features

- **100% Native-First:** Keeps Krita's native dock proportions, button sizes, and typography untouched.
- **Adaptive to Krita Themes:** Automatically matches colors with *Krita darker*, *Krita dark*, *Krita neutral*, *Krita bright*, *Breeze*, and other supported themes.
- **Per-Theme Custom Accents:** Choose curated presets or any custom accent color per theme via **Tools → Scripts → Modern Krita UI: Choose Accent Color...**.
- **Capsule Slider Design:** Rounded slider spinboxes with centered arrows and clean margin spacing.
- **Flat Rounded Layer Checkbox:** Replaces sharp checkboxes in the Layers docker with theme-accented rounded indicators.
- **Dynamic Watcher:** Applies styling to newly opened dockers, dialogs, and popup menus without manual reloading.
- **Circuit-Breaker Safety:** A background recovery mechanism helps recover from unexpected theme-transition issues.
- **Global Font Settings:** Customize global font size without affecting application scaling
---

<img width="1366" height="739" alt="image" src="https://github.com/user-attachments/assets/904f1a4a-b49a-4aad-8281-ec7eb043684a" />

<img width="1366" height="737" alt="image" src="https://github.com/user-attachments/assets/7044cfba-b502-4e92-bacc-61c762bfcb5a" />

---
## Compatibility

- **Tested:** Krita 5.3 with Qt 5.15 / PyQt5 on Windows 10 and Windows 11.
- **Krita 6 / Qt6:** Not yet verified.
- **Linux:** Compatibility is intended but has not yet been verified.

Compatibility may vary depending on the Krita package, Qt version, and Python plugin environment supplied by the distribution.

---

## Maintainer and Development

- **Project maintainer:** `hahfz1678-wq`
- **AI code generation:** Google Gemini

The Python source code was generated with Google Gemini based on project specifications and development directions supplied by the maintainer. The maintainer oversees project direction, feature requirements, integration, testing, documentation, distribution, and ongoing maintenance.

---

## Installation

1. Download latest version from [Releases](../../releases/latest).
2. Open **Krita**.
3. Go to **Tools → Scripts → Import Python Plugin...** and select the downloaded ZIP file.
4. Open **Settings → Configure Krita → Python Plugins Manager** and enable **Modern Krita UI**.
5. Restart Krita.

The ZIP must contain `modern_krita_ui.desktop` and the `modern_krita_ui/` folder at its top level.

---

## How to Customize Accent Color

Open **Tools → Scripts → Modern Krita UI: Choose Accent Color...**.

Select a preset or click **Pick Custom Color...**. Accent switching is applied live (approximately one second) and stored per theme in `modern_krita_ui_data/config.json`.

---

## License

This plugin is distributed under the **GNU General Public License version 3 (GPL-3.0)**, in accordance with Krita's plugin distribution requirements. See the [LICENSE](LICENSE) file for the complete license text.

---

## Disclaimer

This is an independently maintained community plugin. It is not an official Krita project, and it is provided without warranty. Review the source code and install third-party plugins at your own discretion.
