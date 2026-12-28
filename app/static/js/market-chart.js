(() => {
    const panel = document.getElementById("history-panel");
    const chartElement = document.getElementById("stock-chart");
    const status = document.getElementById("history-status");
    const buttons = panel.querySelectorAll("[data-period]");

    let chart = null;
    let stockCode = "";
    let period = "3mo";
    let version = 0;

    async function loadHistory() {
        const currentVersion = ++version;

        if (!window.echarts) {
            status.textContent = "圖表套件載入失敗";
            return;
        }

        if (!chart) {
            chart = echarts.init(chartElement);
        }

        chart.clear();
        chart.resize();
        chart.showLoading();

        status.textContent = "正在取得歷史股價...";

        try {
            const params = new URLSearchParams({
                stock_code: stockCode,
                period: period
            });

            const response = await fetch(
                panel.dataset.url + "?" + params
            );

            const result = await response.json();

            if (currentVersion !== version) return;

            if (!response.ok || result.status !== "ok") {
                throw new Error(
                    result.error || "歷史股價取得失敗"
                );
            }

            drawChart(result.data.records);

            status.textContent = "";

        } catch (error) {
            if (currentVersion === version) {
                status.textContent = error.message;
            }
        } finally {
            if (currentVersion === version) {
                chart.hideLoading();
            }
        }
    }

    function drawChart(records) {
        const dates = records.map(r => r.date);

        const candles = records.map(r => [
            r.open,
            r.close,
            r.low,
            r.high
        ]);

        const upColor = "#dc4545";
        const downColor = "#16a16b";

        function movingAverage(name, key, color) {
            return {
                name: name,
                type: "line",
                data: records.map(r => r[key]),
                showSymbol: false,
                lineStyle: {
                    width: 1.5,
                    color: color
                },
                itemStyle: {
                    color: color
                }
            };
        }

        chart.setOption({
            animation: false,

            legend: {
                data: ["K線", "MA5", "MA10", "MA20", "成交量"],
                top: 8
            },

        tooltip: {
            trigger: "axis",
            renderMode: "richText",
            confine: true,

            axisPointer: {
                type: "cross"
            },

            formatter: function (params) {
                const row = records[params[0]?.dataIndex];

                if (!row) return "";

                const price = value =>
                    value == null ? "--" :
                    Number(value).toLocaleString("zh-TW", {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2
                    });

                return [
                    row.date,
                    "開盤價：" + price(row.open),
                    "收盤價：" + price(row.close),
                    "最高價：" + price(row.high),
                    "最低價：" + price(row.low),
                    "成交量：" + row.volume.toLocaleString() + " 股",
                    "",
                    "MA5：" + price(row.ma5),
                    "MA10：" + price(row.ma10),
                    "MA20：" + price(row.ma20)
                ].join("\n");
            }
        },

            axisPointer: {
                link: [{ xAxisIndex: "all" }]
            },

            grid: [
                {
                    left: 65,
                    right: 30,
                    top: 50,
                    height: "52%"
                },
                {
                    left: 65,
                    right: 30,
                    top: "69%",
                    height: "16%"
                }
            ],

            xAxis: [
                {
                    type: "category",
                    data: dates,
                    axisLabel: { show: false }
                },
                {
                    type: "category",
                    gridIndex: 1,
                    data: dates
                }
            ],

            yAxis: [
                {
                    scale: true,
                    name: "價格",
                    splitLine: {
                        lineStyle: { color: "#edf1f3" }
                    }
                },
                {
                    gridIndex: 1,
                    name: "成交量",
                    splitNumber: 2
                }
            ],

            dataZoom: [
                {
                    type: "inside",
                    xAxisIndex: [0, 1]
                },
                {
                    type: "slider",
                    xAxisIndex: [0, 1],
                    bottom: 0,
                    height: 24
                }
            ],

            series: [
                {
                    name: "K線",
                    type: "candlestick",
                    data: candles,
                    itemStyle: {
                        color: upColor,
                        color0: downColor,
                        borderColor: upColor,
                        borderColor0: downColor
                    }
                },

                movingAverage("MA5", "ma5", "#e6a23c"),
                movingAverage("MA10", "ma10", "#438ac2"),
                movingAverage("MA20", "ma20", "#9467bd"),

                {
                    name: "成交量",
                    type: "bar",
                    xAxisIndex: 1,
                    yAxisIndex: 1,
                    data: records.map(r => ({
                        value: r.volume,
                        itemStyle: {
                            color: r.close > r.open
                                ? upColor
                                : r.close < r.open
                                ? downColor
                                : "#94a3b8"
                        }
                    }))
                }
            ]
        }, true);

        chart.resize();
    }

    document.addEventListener("market:quote-loaded", event => {
        stockCode = event.detail.stockCode;
        loadHistory();
    });

    buttons.forEach(button => {
        button.addEventListener("click", () => {
            period = button.dataset.period;

            buttons.forEach(b => {
                b.classList.toggle("active", b === button);
            });

            if (stockCode) {
                loadHistory();
            }
        });
    });

    window.addEventListener("resize", () => {
        if (chart) chart.resize();
    });
})();