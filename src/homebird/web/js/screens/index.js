// One module per screen. To add one (Video, Invoices...), create the file and add it to this list:
// it gets its tab in the bar and the sidebar, and nothing is shown for a screen that is not listed.
import * as today from "./today.js";
import * as chat from "./chat.js";
import * as clients from "./clients.js";
import * as posts from "./posts.js";
import * as video from "./video.js";
import * as invoices from "./invoices.js";
import * as more from "./more.js";
import * as settings from "./settings.js";

// A screen with `needs = "studio"` only exists for people who use the studio (see caps.js). A screen is { id, nav: { icon, label } | null, render(view, args, ctx) -> optional cleanup, immersive?(args), bleed?, wide? }.
export const screens = [today, chat, clients, posts, video, invoices, settings, more];
