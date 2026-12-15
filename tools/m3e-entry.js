// 星衍放射质控 · M3E 组件库打包入口
//
// 这里只做注册，不写业务逻辑：
//   - @m3e/web/all       注册全部 Material 3 Expressive 自定义元素
//   - @m3e/icons/outlined 按需注册图标（3946 个图标全量会显著增大产物）
//
// 产物为 IIFE 经典脚本 web/static/js/vendor/m3e.bundle.js，
// 由 tools/build_m3e_bundle.mjs 生成，禁止直接手改产物。
//
// 为什么必须是经典脚本：见 AGENTS.md §1 —— 桌面端同时存在 file:// 与 http://
// 两条加载路径，ES 模块在 file:// 下会被 CORS 拦截。

import "@m3e/web/all";

// 通用操作
import "@m3e/icons/outlined/search";
import "@m3e/icons/outlined/settings";
import "@m3e/icons/outlined/save";
import "@m3e/icons/outlined/content_copy";
import "@m3e/icons/outlined/check";
import "@m3e/icons/outlined/close";
import "@m3e/icons/outlined/add";
import "@m3e/icons/outlined/delete";
import "@m3e/icons/outlined/edit";
import "@m3e/icons/outlined/refresh";
import "@m3e/icons/outlined/download";
import "@m3e/icons/outlined/upload";
import "@m3e/icons/outlined/visibility";
import "@m3e/icons/outlined/filter_alt";
import "@m3e/icons/outlined/tune";

// 状态与反馈
import "@m3e/icons/outlined/warning";
import "@m3e/icons/outlined/error";
import "@m3e/icons/outlined/info";
import "@m3e/icons/outlined/check_circle";
import "@m3e/icons/outlined/cancel";

// 导航
import "@m3e/icons/outlined/arrow_back";
import "@m3e/icons/outlined/arrow_forward";
import "@m3e/icons/outlined/chevron_right";
import "@m3e/icons/outlined/keyboard_arrow_down";

// 质控业务
import "@m3e/icons/outlined/fact_check";
import "@m3e/icons/outlined/assignment";
import "@m3e/icons/outlined/dashboard";
import "@m3e/icons/outlined/history";
import "@m3e/icons/outlined/analytics";
import "@m3e/icons/outlined/rule";
import "@m3e/icons/outlined/badge";
import "@m3e/icons/outlined/medical_information";
import "@m3e/icons/outlined/monitor_heart";
import "@m3e/icons/outlined/play_arrow";
import "@m3e/icons/outlined/light_mode";
import "@m3e/icons/outlined/dark_mode";
