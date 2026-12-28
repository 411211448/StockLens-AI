(() => {

    const dashboard = document.getElementById(
        "portfolio-dashboard"
    );

    if (!dashboard) return;

    const refreshButton = document.getElementById(
        "portfolio-refresh"
    );

    const status = document.getElementById(
        "portfolio-status"
    );

    const chartElement = document.getElementById(
        "allocation-chart"
    );

    const allocationEmpty = document.getElementById(
        "allocation-empty"
    );

    const comparison = document.getElementById(
        "portfolio-comparison"
    );

    const comparisonEmpty = document.getElementById(
        "comparison-empty"
    );

    const rows = document.getElementById("holdings-rows");

    let chart = null;
    let loading = false;
    let hasData = false;


    function formatNumber(value, trimZeros = false) {

        if (value === null || value === undefined) {
            return "—";
        }

        const text = String(value);

        if (!/^-?\d+(?:\.\d+)?$/.test(text)) {
            return "—";
        }

        let [integer, decimal] = text.split(".");

        integer = integer.replace(
            /\B(?=(\d{3})+(?!\d))/g,
            ","
        );

        if (trimZeros && decimal) {
            decimal = decimal.replace(/0+$/, "");
        }

        return decimal
            ? `${integer}.${decimal}`
            : integer;
    }


    function formatMoney(value) {
        const formatted = formatNumber(value);

        return formatted === "—"
            ? "—"
            : `NT$ ${formatted}`;
    }


    function formatSigned(value, suffix = "") {

        const formatted = formatNumber(value);

        if (formatted === "—") return "—";

        const sign = Number(value) > 0 ? "+" : "";

        return `${sign}${formatted}${suffix}`;
    }


    function applyProfitColor(element, value) {

        element.classList.remove(
            "profit-positive",
            "profit-negative"
        );

        if (value === null || value === undefined) return;

        const number = Number(value);

        if (number > 0) {
            element.classList.add("profit-positive");
        } else if (number < 0) {
            element.classList.add("profit-negative");
        }
    }


    function setMetric(name, value, type = "money") {

        const element = dashboard.querySelector(
            `[data-metric="${name}"]`
        );

        if (!element) return;

        if (type === "profit") {
            element.textContent = formatSigned(value, " 元");
            applyProfitColor(element, value);

        } else if (type === "percent") {
            element.textContent = formatSigned(value, "%");
            applyProfitColor(element, value);

        } else if (type === "count") {
            element.textContent = value === null
                ? "—"
                : `${formatNumber(value)} 檔`;

        } else {
            element.textContent = formatMoney(value);
        }
    }


    function setStatus(message, type = "") {

        status.className = "portfolio-status";

        if (type) {
            status.classList.add(type);
        }

        status.textContent = message;
    }


    function addCell(row, text, profitValue = null) {

        const cell = document.createElement("td");

        cell.textContent = text;

        if (profitValue !== null) {
            applyProfitColor(cell, profitValue);
        }

        row.appendChild(cell);

        return cell;
    }


    function renderHoldings(positions) {

        rows.replaceChildren();

        document.getElementById(
            "holdings-count"
        ).textContent = `共持有 ${positions.length} 檔股票及 ETF`;

        if (positions.length === 0) {

            const row = document.createElement("tr");

            const cell = document.createElement("td");

            cell.colSpan = 8;
            cell.className = "holdings-empty-cell";

            cell.textContent = "尚無持股，請至交易日誌新增交易。";

            row.appendChild(cell);
            rows.appendChild(row);

            return;
        }


        positions.forEach(position => {

            const row = document.createElement("tr");

            const stockCell = document.createElement("td");

            const code = document.createElement("div");
            code.className = "stock-code";
            code.textContent = position.stock_code;

            const name = document.createElement("div");
            name.className = "stock-name";
            name.textContent = position.stock_name;

            stockCell.append(code, name);
            row.appendChild(stockCell);

            addCell(
                row,
                formatNumber(position.quantity)
            );

            addCell(
                row,
                formatNumber(position.average_cost, true)
            );

            addCell(
                row,
                formatNumber(position.current_price, true)
            );

            addCell(
                row,
                formatNumber(position.market_value)
            );

            addCell(
                row,
                formatSigned(position.unrealized_profit),
                position.unrealized_profit
            );

            addCell(
                row,
                formatSigned(position.return_rate, "%"),
                position.return_rate
            );

            const allocation = position.allocation_pct;

            addCell(
                row,
                allocation === null || allocation === undefined
                    ? "—"
                    : `${formatNumber(allocation)}%`
            );

            rows.appendChild(row);
        });
    }


    function hideAllocation(message) {

        if (chart) {
            chart.dispose();
            chart = null;
        }

        chartElement.hidden = true;
        allocationEmpty.hidden = false;
        allocationEmpty.textContent = message;
    }


    function renderAllocation(data) {

        if (data.positions.length === 0) {

            hideAllocation("尚無持股資料");
            return;
        }

        if (!data.valuation_complete) {

            hideAllocation("部分股價尚未取得，無法計算完整資產配置。");
            return;
        }

        if (!window.echarts) {

            hideAllocation("圖表模組未能載入");
            return;
        }

        const chartData = data.positions
            .filter(position => position.market_value !== null)
            .map(position => ({
                name: `${position.stock_code} ${position.stock_name}`,
                value: Number(position.market_value)
            }));

        const valid = chartData.every(
            item => Number.isFinite(item.value) && item.value > 0
        );

        if (!valid || chartData.length !== data.positions.length) {
            hideAllocation("目前沒有有效的資產配置資料");
            return;
        }

        allocationEmpty.hidden = true;
        chartElement.hidden = false;

        if (!chart) {
            chart = window.echarts.init(chartElement);
        }

        chart.setOption({
            color: [
                "#095b63",
                "#108780",
                "#5aa9a5",
                "#9bcac5",
                "#7898b4",
                "#c5a676"
            ],

            aria: {
                enabled: true
            },

            tooltip: {
                trigger: "item",
                renderMode: "richText",
                formatter: "{b}\n{c} 元 ({d}%)"
            },

            legend: {
                type: "scroll",
                bottom: 0,
                textStyle: {
                    color: "#647684"
                }
            },

            series: [{
                name: "資產配置",
                type: "pie",
                radius: ["48%", "72%"],
                center: ["50%", "45%"],
                data: chartData,

                label: {
                    show: true,
                    formatter: "{d}%"
                },

                itemStyle: {
                    borderColor: "#fff",
                    borderWidth: 3,
                    borderRadius: 5
                }
            }]
        }, true);

        chart.resize();
    }


    function renderComparison(data) {

        const cost = Number(data.holding_cost);
        const value = Number(data.market_value);

        if (
            !data.valuation_complete ||
            data.position_count === 0 ||
            data.market_value === null ||
            !Number.isFinite(cost) ||
            !Number.isFinite(value) ||
            cost <= 0 ||
            value < 0
        ) {

            comparison.hidden = true;
            comparisonEmpty.hidden = false;

            return;
        }

        comparison.hidden = false;
        comparisonEmpty.hidden = true;

        document.getElementById(
            "comparison-cost"
        ).textContent = formatMoney(data.holding_cost);

        document.getElementById(
            "comparison-value"
        ).textContent = formatMoney(data.market_value);

        const maximum = Math.max(cost, value);

        document.getElementById(
            "cost-bar"
        ).style.width = `${cost / maximum * 100}%`;

        document.getElementById(
            "value-bar"
        ).style.width = `${value / maximum * 100}%`;
    }


    function renderPortfolio(data) {

        setMetric("market_value", data.market_value);

        setMetric("holding_cost", data.holding_cost);

        setMetric(
            "unrealized_profit",
            data.unrealized_profit,
            "profit"
        );

        setMetric(
            "return_rate",
            data.return_rate,
            "percent"
        );

        setMetric(
            "realized_profit",
            data.realized_profit,
            "profit"
        );

        setMetric(
            "position_count",
            data.position_count,
            "count"
        );

        const dates = Array.isArray(data.trading_dates)
            ? data.trading_dates
            : [];

        document.getElementById(
            "portfolio-date"
        ).textContent = dates.length
            ? `報價交易日期：${dates.join("、")}`
            : "尚無可用報價日期";

        document.getElementById(
            "portfolio-note"
        ).textContent =
            `資料來源：${data.source || "臺灣證券交易所"}`
            + "｜每日成交資訊，非盤中即時報價。"
            + ` ${data.note || ""}`;

        renderHoldings(data.positions);
        renderAllocation(data);
        renderComparison(data);

        if (data.position_count === 0) {

            setStatus("目前尚無持股，請先新增交易紀錄。");

        } else if (!data.valuation_complete) {

            setStatus(
                `已取得 ${data.priced_count} / ${data.position_count} 檔報價。`
                + "部分估值資料不足，暫不顯示整體市值與報酬率。",
                "warning"
            );

        } else if (dates.length > 1) {

            setStatus(
                "各持股報價日期不完全相同，請注意資料時間差異。",
                "warning"
            );

        } else {

            setStatus(
                `資料更新完成，已取得 ${data.priced_count} 檔持股報價。`
            );
        }
    }


    async function loadPortfolio() {

        if (loading) return;

        loading = true;

        refreshButton.disabled = true;
        refreshButton.textContent = "更新中...";

        dashboard.setAttribute("aria-busy", "true");

        setStatus("正在取得交易紀錄與最近收盤價...");

        try {

            const response = await fetch(
                dashboard.dataset.url,
                { cache: "no-store" }
            );

            const result = await response.json();

            if (
                !response.ok ||
                result.status !== "ok" ||
                !result.data ||
                !Array.isArray(result.data.positions)
            ) {
                throw new Error(
                    result.message || "無法取得投資組合"
                );
            }

            renderPortfolio(result.data);

            hasData = true;

        } catch (error) {

            setStatus(
                hasData
                    ? "更新失敗，目前保留上一次成功取得的資料。"
                    : "目前無法取得投資組合，請稍後重新整理。",
                "error"
            );

        } finally {

            loading = false;

            refreshButton.disabled = false;
            refreshButton.textContent = "更新投資組合";

            dashboard.setAttribute("aria-busy", "false");
        }
    }


    refreshButton.addEventListener(
        "click",
        loadPortfolio
    );

    window.addEventListener("resize", () => {
        if (chart) chart.resize();
    });

    loadPortfolio();

})();