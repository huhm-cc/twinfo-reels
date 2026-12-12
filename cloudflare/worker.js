// Taiwan INFO Reels 定時觸發器：Cloudflare Cron 每 10 分鐘叫 GitHub 跑 auto.yml。
// auto.yml 自己判斷 10～110 分鐘內有沒有要做的時段（08:00、12:20、20:00、22:00），沒有就立刻結束。
const REPO = "huhm-cc/twinfo-reels";

async function dispatch(env) {
  const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/auto.yml/dispatches`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${env.GH_TOKEN}`,
      "Accept": "application/vnd.github+json",
      "User-Agent": "twinfo-reels-cron",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: "main", inputs: { slot: "", dry_run: "false" } }),
  });
  return { status: r.status, body: r.status === 204 ? "" : await r.text() };
}

export default {
  async scheduled(event, env, ctx) {
    const res = await dispatch(env);
    console.log("dispatch", event.cron, res.status, res.body);
    if (res.status !== 204) throw new Error(`GitHub dispatch 失敗 ${res.status} ${res.body}`);
  },
  async fetch(req, env) {
    return new Response("twinfo-reels-cron OK：每 10 分鐘觸發 GitHub auto.yml\n", { headers: { "content-type": "text/plain; charset=utf-8" } });
  },
};
