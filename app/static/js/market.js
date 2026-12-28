const form = document.getElementById("market-form");
const stockInput = document.getElementById("stock-code");
const searchButton = document.getElementById("market-button");
const statusText = document.getElementById("market-status");
const resultPanel = document.getElementById("market-result");

function setText(id, value) {
    document.getElementById(id).textContent = value;
}

function formatNumber(value, digits = 2) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
        return "—";
    }

    return value.toLocaleString("zh-TW", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits
    });
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const stockCode = stockInput.value.trim().toUpperCase();

    if (!stockCode) {
        statusText.textContent = "請輸入股票代號。";
        return;
    }

    searchButton.disabled = true;
    searchButton.textContent = "查詢中...";
    statusText.textContent = "正在取得股票資料...";
    resultPanel.hidden = true;

    try {
        const url = form.dataset.url
            + "?stock_code="
            + encodeURIComponent(stockCode);

        const response = await fetch(url);
        const result = await response.json();

        if (!response.ok || result.status !== "ok") {
            throw new Error(result.error || "查詢失敗");
        }

        const stock = result.data;

        setText("stock-name", stock.stock_name);

        setText(
            "quote-meta",
            stock.stock_code + " · " + stock.market
            + " · " + stock.trading_date
        );

        setText("close-price", formatNumber(stock.close_price));
        setText("open-price", formatNumber(stock.open_price));
        setText("high-price", formatNumber(stock.high_price));
        setText("low-price", formatNumber(stock.low_price));
        setText("volume", formatNumber(stock.volume, 0));

        setText(
            "quote-source",
            "資料來源：" + stock.source
            + "｜每日成交資訊，非盤中即時報價"
        );

        statusText.textContent = "";
        resultPanel.hidden = false;
        document.dispatchEvent(
            new CustomEvent("market:quote-loaded", {
                detail: {
                    stockCode: stock.stock_code
                }
            })
        );

    } catch (error) {
        statusText.textContent = error.message;

    } finally {
        searchButton.disabled = false;
        searchButton.textContent = "搜尋股票";
    }
});
(() => {
    const form = document.getElementById("market-form");
    const input = document.getElementById("stock-code");
    const list = document.getElementById("market-suggestions");
    const panel = document.getElementById("market-result");

    let timer;
    let version = 0;
    let selectedCode = "";

    function clearSuggestions() {
        clearTimeout(timer);
        version++;
        list.replaceChildren();
        list.hidden = true;
    }

    function selectStock(stock) {
        clearSuggestions();
        input.value = stock.stock_code;
        selectedCode = stock.stock_code;
        form.requestSubmit();
        selectedCode = "";
    }

    async function searchStocks(keyword, submit = false) {
        const currentVersion = ++version;

        try {
            const response = await fetch(
                list.dataset.url + "?q=" +
                encodeURIComponent(keyword)
            );

            const result = await response.json();

            if (currentVersion !== version) return;

            if (!response.ok || result.status !== "ok") {
                throw new Error(result.error || "搜尋失敗");
            }

            const stocks = result.data;

            const exact = stocks.filter(stock =>
                stock.stock_name === keyword ||
                stock.stock_code === keyword
            );

            if (submit && exact.length === 1) {
                selectStock(exact[0]);
                return;
            }

            if (submit && stocks.length === 1) {
                selectStock(stocks[0]);
                return;
            }

            list.replaceChildren();
            list.hidden = false;

            if (stocks.length === 0) {
                list.textContent = "查無符合的股票";
                return;
            }

            stocks.forEach(stock => {
                const item = document.createElement("button");

                item.type = "button";
                item.className = "stock-suggestion";
                item.textContent =
                    stock.stock_code + "　" + stock.stock_name;

                item.addEventListener("click", () => {
                    selectStock(stock);
                });

                list.appendChild(item);
            });

        } catch (error) {
            if (currentVersion !== version) return;

            list.textContent = error.message;
            list.hidden = false;
        }
    }

    function scheduleSearch() {
        clearSuggestions();

        const keyword = input.value.trim();

        if (!keyword) return;

        timer = setTimeout(() => {
            searchStocks(keyword);
        }, 350);
    }

    input.addEventListener("input", event => {
        if (!event.isComposing) {
            scheduleSearch();
        }
    });

    input.addEventListener("compositionend", scheduleSearch);

    input.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            clearSuggestions();
        }
    });

    form.addEventListener("submit", event => {
        const keyword = input.value.trim();

        if (
            !keyword ||
            keyword === selectedCode ||
            /^\d[0-9A-Z]{3,9}$/i.test(keyword)
        ) {
            clearSuggestions();
            return;
        }

        event.preventDefault();
        event.stopImmediatePropagation();

        clearSuggestions();

        if (panel) panel.hidden = true;

        searchStocks(keyword, true);

    }, true);
})();

(() => {
    const analysisLink = document.getElementById(
        "ai-analysis-link"
    );

    if (!analysisLink) return;

    document.addEventListener("market:quote-loaded", event => {
        const stockCode = String(
            event.detail?.stockCode ?? ""
        ).trim().toUpperCase();

        if (!/^\d{4,6}[A-Z]?$/.test(stockCode)) {
            analysisLink.hidden = true;
            analysisLink.removeAttribute("href");
            return;
        }

        const url = new URL(
            analysisLink.dataset.agentUrl,
            window.location.origin
        );

        url.searchParams.set("stock_code", stockCode);

        analysisLink.href = url.toString();
        analysisLink.textContent = `交由 AI 分析 ${stockCode}`;
        analysisLink.hidden = false;
    });
})();