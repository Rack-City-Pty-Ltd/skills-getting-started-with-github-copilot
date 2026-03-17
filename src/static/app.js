document.addEventListener("DOMContentLoaded", () => {
  const productsList = document.getElementById("products-list");
  const categoryFilter = document.getElementById("category-filter");
  const messageDiv = document.getElementById("message");
  const userInfo = document.getElementById("user-info");
  const loginButtons = document.getElementById("login-buttons");
  const userNameSpan = document.getElementById("user-name");
  const logoutBtn = document.getElementById("logout-btn");

  // ── Auth ────────────────────────────────────────────────────────────────
  async function loadUserProfile() {
    try {
      const resp = await fetch("/auth/me", { credentials: "include" });
      if (resp.ok) {
        const user = await resp.json();
        userNameSpan.textContent = user.name || user.email || "Signed in";
        userInfo.classList.remove("hidden");
        loginButtons.classList.add("hidden");
      }
    } catch (_) {
      // Not logged in — show login buttons (already visible)
    }
  }

  logoutBtn.addEventListener("click", async () => {
    await fetch("/auth/logout", { method: "POST", credentials: "include" });
    userInfo.classList.add("hidden");
    loginButtons.classList.remove("hidden");
    userNameSpan.textContent = "";
  });

  // ── Products ─────────────────────────────────────────────────────────────
  async function fetchProducts(category = "") {
    try {
      const url = category ? `/products?category=${encodeURIComponent(category)}` : "/products";
      const response = await fetch(url);
      const products = await response.json();

      productsList.innerHTML = "";

      const entries = Object.values(products);
      if (entries.length === 0) {
        productsList.innerHTML = "<p>No products found in this category.</p>";
        return;
      }

      entries.forEach((product) => {
        const card = document.createElement("div");
        card.className = "product-card";

        const inStock = product.stock > 0;
        const stockLabel = inStock ? `${product.stock} in stock` : "Out of stock";
        const stockClass = inStock ? "in-stock" : "out-of-stock";

        card.innerHTML = `
          <div class="product-category">${product.category}</div>
          <h3>${product.name}</h3>
          <p class="product-description">${product.description}</p>
          <p class="product-sku">SKU: ${product.sku}</p>
          <div class="product-footer">
            <span class="product-price">$${product.price.toFixed(2)}</span>
            <span class="stock-badge ${stockClass}">${stockLabel}</span>
          </div>
          <button class="btn btn-primary add-to-cart" data-id="${product.id}" data-name="${product.name}" ${!inStock ? "disabled" : ""}>
            ${inStock ? "Add to Cart" : "Out of Stock"}
          </button>
        `;

        productsList.appendChild(card);
      });

      // Attach cart handlers
      document.querySelectorAll(".add-to-cart").forEach((btn) => {
        btn.addEventListener("click", () => {
          showMessage(`"${btn.dataset.name}" added to cart!`, "success");
        });
      });
    } catch (error) {
      productsList.innerHTML = "<p>Failed to load products. Please try again later.</p>";
      console.error("Error fetching products:", error);
    }
  }

  categoryFilter.addEventListener("change", () => {
    fetchProducts(categoryFilter.value);
  });

  function showMessage(text, type) {
    messageDiv.textContent = text;
    messageDiv.className = type;
    messageDiv.classList.remove("hidden");
    setTimeout(() => messageDiv.classList.add("hidden"), 4000);
  }

  // ── Init ──────────────────────────────────────────────────────────────────
  loadUserProfile();
  fetchProducts();
});
