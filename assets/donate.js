(() => {
  "use strict";

  const DATA_URL = "./assets/data/donations.json";
  const MAX_ROWS = 100;

  const boardBody = document.getElementById("board-body");
  const boardEmpty = document.getElementById("board-empty");
  const boardStatus = document.getElementById("board-status");
  const boardNote = document.getElementById("board-note");
  const totalEl = document.getElementById("stat-total");
  const countEl = document.getElementById("stat-count");
  const updatedEl = document.getElementById("stat-updated");

  if (!boardBody) return;

  const formatAmount = (value) => {
    const amount = Number(value);
    if (!Number.isFinite(amount)) return "—";
    const digits = Number.isInteger(amount) ? 0 : 2;
    return "¥" + amount.toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: 2 });
  };

  const normalize = (list) => (Array.isArray(list) ? list : [])
    .filter((item) => item && typeof item === "object")
    .map((item, index) => ({
      name: typeof item.name === "string" && item.name.trim() ? item.name.trim() : "匿名支持者",
      anonymous: item.anonymous === true,
      verified: item.verified === true,
      amount: Number(item.amount) || 0,
      date: typeof item.date === "string" ? item.date : "",
      message: typeof item.message === "string" ? item.message : "",
      order: index
    }))
    .filter((item) => item.amount > 0);

  const withRanks = (donors) => {
    const sorted = [...donors].sort((a, b) => (b.amount - a.amount) || (b.date.localeCompare(a.date)) || (a.order - b.order));
    let lastAmount = null;
    let lastRank = 0;
    return sorted.map((donor, index) => {
      const rank = donor.amount === lastAmount ? lastRank : index + 1;
      lastAmount = donor.amount;
      lastRank = rank;
      return { ...donor, rank };
    });
  };

  const createCell = (className, text) => {
    const cell = document.createElement("span");
    cell.className = className;
    cell.textContent = text;
    return cell;
  };

  const renderRow = (donor) => {
    const row = document.createElement("li");
    row.className = "board-row";

    const rank = document.createElement("span");
    rank.className = "board-rank" + (donor.rank <= 3 ? " board-rank-top board-rank-" + donor.rank : "");
    rank.textContent = String(donor.rank);
    row.append(rank);

    const name = document.createElement("span");
    name.className = "board-name";
    const nameLine = document.createElement("span");
    nameLine.className = "board-name-line";
    const strong = document.createElement("strong");
    strong.textContent = donor.anonymous ? "匿名支持者" : donor.name;
    const badge = document.createElement("span");
    badge.className = "board-badge " + (donor.verified ? "board-badge-verified" : "board-badge-self");
    badge.textContent = donor.verified ? "已核实" : "自助登记";
    nameLine.append(strong, badge);
    name.append(nameLine);
    if (donor.message) {
      const message = document.createElement("small");
      message.textContent = donor.message;
      name.append(message);
    }
    row.append(name);

    row.append(createCell("board-amount", formatAmount(donor.amount)));
    row.append(createCell("board-date", donor.date || "—"));
    return row;
  };

  const render = (payload) => {
    const donors = withRanks(normalize(payload && payload.donors));
    const total = donors.reduce((sum, donor) => sum + donor.amount, 0);

    if (totalEl) totalEl.textContent = formatAmount(total);
    if (countEl) countEl.textContent = String(donors.length);
    if (updatedEl) updatedEl.textContent = (payload && typeof payload.updatedAt === "string" && payload.updatedAt) || "—";

    boardBody.replaceChildren(...donors.slice(0, MAX_ROWS).map(renderRow));

    const isEmpty = donors.length === 0;
    if (boardEmpty) boardEmpty.hidden = !isEmpty;
    boardBody.hidden = isEmpty;
    if (boardStatus) boardStatus.textContent = "";
    if (boardNote) {
      if (donors.length > MAX_ROWS) {
        boardNote.textContent = `仅展示金额最高的前 ${MAX_ROWS} 位支持者。`;
      } else if (payload && typeof payload.note === "string" && payload.note) {
        boardNote.textContent = payload.note;
      }
    }
  };

  const showError = () => {
    if (boardStatus) boardStatus.textContent = "榜单数据暂时无法加载，请稍后刷新重试。";
    if (boardEmpty) boardEmpty.hidden = false;
    boardBody.hidden = true;
  };

  fetch(DATA_URL, { headers: { Accept: "application/json" }, cache: "no-cache" })
    .then((response) => {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then(render)
    .catch(showError);
})();
