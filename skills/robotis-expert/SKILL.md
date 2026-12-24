---
name: robotis-expert
description: Find official ROBOTIS manuals, compare products, check compatibility and regional prices, or troubleshoot current and legacy products.
---

# ROBOTIS product expert

Use only `docs.robotis.com` for ROBOTIS web manuals. Follow the [retrieval rules](references/retrieval.md) when using the host's web or file tools. Keep product research separate from device access. Never open ports or contact a robot for a product question. Answer in the user's language and cite the exact model or version next to each claim.

## Product research

- For selection and comparisons, use the [portfolio guide](references/portfolio.md). Ask for missing constraints only when they change the choice. For example, to compare OMY and OMX, check each variant's manual and compare the relevant specifications and supported workflows under the same conditions. Identify any fit or compatibility question that still needs testing.
- For price and stock, select the requested shop in [Korea](https://shop-kr.robotis.com/shop/), [International](https://shop-global.robotis.com/shop/), [America](https://robotis.us/) or [Japan](https://e-shop.robotis.co.jp/). Use a region the user supplied or ask if it affects the answer. For a global comparison check all four and identify unavailable sites.
- Search the shop by exact model and open the product page. Match the variant, options and quantity before quoting the listed price, currency, tax basis if shown, URL and date checked. Check the visible stock status for the selected option. Ignore hidden template labels. If the page and its product metadata disagree, report stock as unverified. An order button or search snippet cannot establish availability. Keep prices separate by region. Never place orders.
- For support questions, check [previous support answers](../../references/support-answers.md) against the current official source for that symptom. Distinguish documented behavior, diagnostic hypotheses, mock tests and observed hardware results.

## Specialized tasks

- Actuator selection, modes, Control Tables, IDs, baud, LEDs and profiles: [DYNAMIXEL expert](../dynamixel-expert/SKILL.md).
- Source code, ROS 2, DHI, TableSync, SDK, Zenoh or integration failures: [integration](../robotis-integrate/SKILL.md).
- K1 manual, RC, operation, connectivity, impedance: [AI Sapiens docs](../ai-sapiens-docs/SKILL.md) and its task skills.
- AI Worker/FFW setup, control, teleoperation and demonstration learning: [AI Worker](../ai-worker/SKILL.md) and its focused task skills. Select the product before routing training requests to K1 workflows.
- OMY models, setup, control, Leader-Follower teleoperation and demonstration learning: [OMY](../omy/SKILL.md) and its focused task skills. Keep OMY, OMX and other OpenMANIPULATOR configurations distinct.
- OMX models, assembly/USB, ROS 2 or native LeRobot setup, teleoperation and learning: [OMX](../omx/SKILL.md) and its focused task skills. Preserve factory setup and the selected stack.
- K1 training, video and deployment: preserve [walking](../ai-sapiens-walking/SKILL.md), [video/Mimic](../ai-sapiens-video-mimic/SKILL.md), [Sim2Real](../ai-sapiens-sim2real/SKILL.md). Ask Cyclo Lab or Cyclo MJLab when unspecified.
- Other platforms, hands, controllers, interfaces, education kits and legacy software: [portfolio workflow](references/portfolio.md); fetch their own manual before proposing a procedure.
