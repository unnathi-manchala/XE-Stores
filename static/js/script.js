document.addEventListener("DOMContentLoaded", () => {
  const html = document.documentElement;
  const savedTheme = localStorage.getItem("theme");
  if (savedTheme) html.setAttribute("data-bs-theme", savedTheme);

  document.getElementById("darkModeToggle")?.addEventListener("click", () => {
    const next = html.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
    html.setAttribute("data-bs-theme", next);
    localStorage.setItem("theme", next);
  });

  document.querySelectorAll(".needs-validation").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });

  document.querySelectorAll(".confirm-delete").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!confirm("Delete this record?")) event.preventDefault();
    });
  });

  document.querySelectorAll(".edit-customer").forEach((button) => {
    button.addEventListener("click", () => {
      customerId.value = button.dataset.id;
      customerName.value = button.dataset.name || "";
      customerEmail.value = button.dataset.email || "";
      customerPhone.value = button.dataset.phone || "";
      customerGstin.value = button.dataset.gstin || "";
      customerAddress.value = button.dataset.address || "";
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  document.querySelectorAll(".edit-product").forEach((button) => {
    button.addEventListener("click", () => {
      productId.value = button.dataset.id;
      productName.value = button.dataset.name || "";
      productCategory.value = button.dataset.category || "";
      productBarcode.value = button.dataset.barcode || "";
      productPrice.value = button.dataset.price || 0;
      productTax.value = button.dataset.tax || 0;
      productStock.value = button.dataset.stock || 0;
      productThreshold.value = button.dataset.threshold || 5;
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  const billItems = document.getElementById("billItems");
  const catalog = document.getElementById("productCatalog");
  const productSearch = document.getElementById("productSearch");
  const emptyBill = document.getElementById("emptyBill");
  const recalc = () => {
    if (!billItems) return;
    let subtotal = 0;
    let taxTotal = 0;
    billItems.querySelectorAll("tbody tr").forEach((row) => {
      const qty = Number(row.querySelector(".qty-input")?.value || 0);
      const price = Number(row.dataset.price || 0);
      const tax = Number(row.dataset.tax || 0);
      const lineSubtotal = price * qty;
      const lineTax = lineSubtotal * tax / 100;
      row.querySelector(".line-total").textContent = (lineSubtotal + lineTax).toFixed(2);
      subtotal += lineSubtotal;
      taxTotal += lineTax;
    });
    const discountPercent = Math.min(Math.max(Number(document.getElementById("discount")?.value || 0), 0), 100);
    const discountAmount = (subtotal + taxTotal) * discountPercent / 100;
    document.getElementById("subtotal").textContent = `Rs. ${subtotal.toFixed(2)}`;
    document.getElementById("taxTotal").textContent = `Rs. ${taxTotal.toFixed(2)}`;
    document.getElementById("discountAmount").textContent = `Rs. ${discountAmount.toFixed(2)}`;
    document.getElementById("grandTotal").textContent = `Rs. ${Math.max(subtotal + taxTotal - discountAmount, 0).toFixed(2)}`;
    if (emptyBill) emptyBill.hidden = billItems.querySelectorAll("tbody tr").length > 0;
  };

  const addCatalogProduct = () => {
    if (!catalog || !catalog.value) return;
    const option = catalog.selectedOptions[0];
    const existing = billItems.querySelector(`tr[data-product-id="${catalog.value}"]`);
    if (existing) {
      const qty = existing.querySelector(".qty-input");
      qty.value = Number(qty.value || 0) + 1;
      recalc();
      return;
    }
    const row = document.createElement("tr");
    row.dataset.productId = catalog.value;
    row.dataset.price = option.dataset.price || "0";
    row.dataset.tax = option.dataset.tax || "0";
    row.innerHTML = `
      <td>
        <input type="hidden" name="product_id[]" value="${catalog.value}">
        <strong>${option.textContent.split("|")[0].trim()}</strong>
        <div class="text-muted small">Available stock: ${option.dataset.stock || 0}</div>
      </td>
      <td><input class="form-control qty-input" type="number" name="quantity[]" min="1" max="${option.dataset.stock || 1}" value="1"></td>
      <td class="unit-price">${Number(option.dataset.price || 0).toFixed(2)}</td>
      <td class="tax-rate">${option.dataset.tax || 0}%</td>
      <td class="line-total">0.00</td>
      <td><button type="button" class="btn btn-sm btn-outline-danger remove-line"><i class="bi bi-x-lg"></i></button></td>
    `;
    billItems.querySelector("tbody").appendChild(row);
    catalog.value = "";
    if (productSearch) productSearch.value = "";
    Array.from(catalog.options).forEach((item) => item.hidden = false);
    recalc();
  };

  productSearch?.addEventListener("input", () => {
    const term = productSearch.value.trim().toLowerCase();
    Array.from(catalog.options).forEach((option, index) => {
      if (index === 0) return;
      option.hidden = term && !(option.dataset.search || option.textContent).toLowerCase().includes(term);
    });
    const firstMatch = Array.from(catalog.options).find((option, index) => index > 0 && !option.hidden);
    catalog.value = firstMatch ? firstMatch.value : "";
  });
  document.getElementById("addSelectedProduct")?.addEventListener("click", addCatalogProduct);
  catalog?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      addCatalogProduct();
    }
  });
  billItems?.addEventListener("input", recalc);
  billItems?.addEventListener("click", (event) => {
    const button = event.target.closest(".remove-line");
    if (button) {
      button.closest("tr").remove();
      recalc();
    }
  });
  document.getElementById("discount")?.addEventListener("input", recalc);
  recalc();

  const makeChart = (id, type = "line") => {
    const canvas = document.getElementById(id);
    if (!canvas || !window.Chart) return;
    new Chart(canvas, {
      type,
      data: {
        labels: JSON.parse(canvas.dataset.labels || "[]"),
        datasets: [{
          label: "Revenue",
          data: JSON.parse(canvas.dataset.values || "[]"),
          borderColor: "#2454a6",
          backgroundColor: "rgba(15, 139, 141, .2)",
          tension: .35,
          fill: type === "line"
        }]
      },
      options: { responsive: true, plugins: { legend: { display: false } } }
    });
  };
  makeChart("salesChart");
  makeChart("productChart", "bar");
});
