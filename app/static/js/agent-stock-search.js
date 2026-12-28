(() => {
    function setupStockSearch(inputId, resultsId, selectedId) {
        const input = document.getElementById(inputId);
        const results = document.getElementById(resultsId);
        const selected = document.getElementById(selectedId);

        if (!input || !results || !selected) return;

        let timer;
        let controller;
        let version = 0;

        function closeResults() {
            clearTimeout(timer);
            controller?.abort();
            version++;
            results.hidden = true;
            results.replaceChildren();
        }

        function showMessage(message) {
            const text = document.createElement("p");
            text.className = "research-stock-message";
            text.textContent = message;

            results.replaceChildren(text);
            results.hidden = false;
        }

        function search() {
            closeResults();

            selected.hidden = true;
            selected.textContent = "";

            const keyword = input.value.trim();

            if (!keyword) return;

            const requestVersion = version;

            timer = setTimeout(async () => {
                controller = new AbortController();

                showMessage("搜尋中...");

                try {
                    const response = await fetch(
                        `/api/market/search?q=${encodeURIComponent(keyword)}`,
                        {
                            signal: controller.signal,
                            cache: "no-store"
                        }
                    );

                    const data = await response.json();

                    if (requestVersion !== version) return;

                    if (!response.ok || data.status !== "ok") {
                        throw new Error("搜尋失敗");
                    }

                    results.replaceChildren();

                    if (!Array.isArray(data.data)) throw new Error("搜尋結果格式異常");
                    const valid = data.data.filter(stock => stock && typeof stock.stock_code === "string" &&
                        /^[0-9]{4,6}[A-Z]?$/.test(stock.stock_code) &&
                        typeof stock.stock_name === "string" && stock.stock_name.trim());
                    if (data.data.length && !valid.length) throw new Error("搜尋結果的代號格式異常");
                    if (!valid.length) {
                        showMessage("查無相關股票或 ETF");
                        return;
                    }

                    valid.forEach(stock => {
                        const button = document.createElement("button");
                        button.type = "button";
                        button.className = "research-stock-option";

                        const name = document.createElement("span");
                        name.textContent = stock.stock_name;

                        const code = document.createElement("span");
                        code.className = "research-stock-code";
                        code.textContent = stock.stock_code;

                        button.append(name, code);

                        button.addEventListener("click", () => {
                            closeResults();

                            input.value = stock.stock_code;

                            selected.textContent =
                                `${stock.stock_name}（${stock.stock_code}）`;

                            selected.hidden = false;
                            document.dispatchEvent(new Event("stocklens:stock-selected"));
                        });

                        results.appendChild(button);
                    });

                    results.hidden = false;

                } catch (error) {
                    if (
                        error.name !== "AbortError" &&
                        requestVersion === version
                    ) {
                        showMessage("暫時無法搜尋，請稍後再試");
                    }
                }
            }, 250);
        }

        input.addEventListener("input", event => {
            if (!event.isComposing) search();
        });

        document.addEventListener("stocklens:research-reset", closeResults);
        input.addEventListener("compositionstart", closeResults);
        input.addEventListener("compositionend", search);

        input.addEventListener("keydown", event => {
            if (event.key === "Escape") {
                closeResults();
            }
        });

        document.addEventListener("click", event => {
            if (!input.contains(event.target) &&
                !results.contains(event.target)) {
                closeResults();
            }
        });
    }

    setupStockSearch(
        "researchCodeA",
        "researchResultsA",
        "researchSelectedA"
    );

    setupStockSearch(
        "researchCodeB",
        "researchResultsB",
        "researchSelectedB"
    );
})();