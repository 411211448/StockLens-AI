(() => {
    const panel = document.getElementById("fundamentals-panel");
    const grid = document.getElementById("fundamentals-grid");
    const status = document.getElementById("fundamentals-status");
    const source = document.getElementById("fundamentals-source");
    const type = document.getElementById("fundamentals-type");

    let version = 0;

    const definitions = [
        {
            key: "pe",
            name: "本益比（P/E）",
            unit: " 倍",
            description: "股價相對於每股盈餘的倍數"
        },
        {
            key: "eps",
            name: "每股盈餘（EPS）",
            unit: " 元",
            description: "每股所對應的獲利"
        },
        {
            key: "roe_pct",
            name: "股東權益報酬率（ROE）",
            unit: "%",
            description: "股東權益的獲利效率"
        },
        {
            key: "dividend_yield_pct",
            name: "殖利率",
            unit: "%",
            description: "股利相對股價的比率"
        },
        {
            key: "net_margin_pct",
            name: "淨利率",
            unit: "%",
            description: "營收轉為淨利的比例"
        },
        {
            key: "pb",
            name: "股價淨值比（P/B）",
            unit: " 倍",
            description: "股價相對於每股淨值的倍數"
        }
    ];

    async function loadFundamentals(stockCode) {
        const currentVersion = ++version;

        grid.replaceChildren();
        type.textContent = "";
        source.textContent = "";
        status.textContent = "正在取得金融指標...";

        try {
            const response = await fetch(
                panel.dataset.url + "?stock_code=" +
                encodeURIComponent(stockCode)
            );

            const result = await response.json();

            if (currentVersion !== version) return;

            if (!response.ok || result.status !== "ok") {
                throw new Error(
                    result.error || "金融指標取得失敗"
                );
            }

            renderFundamentals(result.data);

            status.textContent = "";

        } catch (error) {
            if (currentVersion === version) {
                status.textContent = error.message;
            }
        }
    }

    function renderFundamentals(data) {
        const isETF = data.asset_type === "ETF";

        type.textContent = isETF ? "ETF" : "上市股票";

        definitions.forEach(definition => {
            const card = document.createElement("article");
            card.className = "fundamental-card";

            const label = document.createElement("p");
            label.className = "fundamental-label";
            label.textContent = definition.name;

            const value = document.createElement("h3");
            value.className = "fundamental-value";

            const description = document.createElement("small");
            description.textContent = definition.description;

            const raw = data.metrics[definition.key];

            if (data.not_applicable.includes(definition.key)) {
                value.textContent = "不適用";
                value.classList.add("unavailable");

                description.textContent =
                    "不適用於 ETF 的公司財務指標";

            } else if (!Number.isFinite(raw)) {
                value.textContent = "暫無資料";
                value.classList.add("unavailable");

            } else {
                value.textContent =
                    raw.toFixed(2) + definition.unit;
            }

            if (isETF && definition.key === "pe") {
                label.textContent = "ETF 本益比";

                description.textContent =
                    "資料商提供的 ETF 本益比統計";
            }

            if (isETF && definition.key === "dividend_yield_pct") {
                label.textContent = "ETF 殖利率";

                description.textContent =
                    "資料商提供的基金殖利率";
            }

            card.appendChild(label);
            card.appendChild(value);
            card.appendChild(description);

            grid.appendChild(card);
        });

        const time = new Date(
            data.retrieved_at
        ).toLocaleString("zh-TW", {
            timeZone: "Asia/Taipei",
            hour12: false
        });

        source.textContent =
            "資料來源：" + data.source +
            "｜取得時間：" + time +
            "｜非即時財報資料";
    }

    document.addEventListener(
        "market:quote-loaded",
        event => {
            loadFundamentals(event.detail.stockCode);
        }
    );
})();