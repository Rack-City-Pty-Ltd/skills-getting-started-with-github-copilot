const SCIM_TOKEN = "demo-scim-token"; // populated server-side in production

document.addEventListener("DOMContentLoaded", () => {
  const loginScreen = document.getElementById("login-screen");
  const adminDashboard = document.getElementById("admin-dashboard");
  const adminUserInfo = document.getElementById("admin-user-info");
  const adminUserName = document.getElementById("admin-user-name");
  const adminRoleBadge = document.getElementById("admin-role-badge");
  const adminLogoutBtn = document.getElementById("admin-logout-btn");

  // ── Auth ────────────────────────────────────────────────────────────────
  async function loadAdminProfile() {
    try {
      const resp = await fetch("/admin/me", { credentials: "include" });
      if (resp.ok) {
        const user = await resp.json();
        adminUserName.textContent = user.name || user.email;
        adminRoleBadge.textContent = user.role;
        adminRoleBadge.className = `badge ${user.role === "admin" ? "badge-admin" : "badge-standard"}`;
        adminUserInfo.classList.remove("hidden");
        loginScreen.classList.add("hidden");
        adminDashboard.classList.remove("hidden");
        loadProducts();
      }
    } catch (_) {
      // Not authenticated
    }
  }

  adminLogoutBtn.addEventListener("click", async () => {
    await fetch("/admin/auth/logout", { method: "POST", credentials: "include" });
    adminDashboard.classList.add("hidden");
    adminUserInfo.classList.add("hidden");
    loginScreen.classList.remove("hidden");
  });

  // ── Navigation ─────────────────────────────────────────────────────────
  document.querySelectorAll(".nav-link").forEach((link) => {
    link.addEventListener("click", () => {
      document.querySelectorAll(".nav-link").forEach((l) => l.classList.remove("active"));
      link.classList.add("active");

      const target = link.dataset.section;
      document.getElementById("section-inventory").classList.toggle("hidden", target !== "inventory");
      document.getElementById("section-users").classList.toggle("hidden", target !== "users");

      if (target === "users") loadScimUsers();
    });
  });

  // ── Products ─────────────────────────────────────────────────────────
  async function loadProducts() {
    const wrapper = document.getElementById("products-table-wrapper");
    try {
      const resp = await fetch("/products");
      const products = await resp.json();
      const items = Object.values(products);

      if (items.length === 0) {
        wrapper.innerHTML = "<p>No products.</p>";
        return;
      }

      wrapper.innerHTML = `
        <table class="admin-table">
          <thead>
            <tr>
              <th>SKU</th><th>Name</th><th>Category</th><th>Price</th><th>Stock</th><th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${items.map((p) => `
              <tr id="row-${p.id}">
                <td>${p.sku || "—"}</td>
                <td>${p.name}</td>
                <td>${p.category}</td>
                <td>$${p.price.toFixed(2)}</td>
                <td>
                  <input type="number" class="stock-input" min="0" value="${p.stock}"
                    style="width:70px; padding:4px 6px; border:1px solid #ddd; border-radius:4px;"
                    data-id="${p.id}" />
                </td>
                <td>
                  <button class="btn btn-primary save-stock" data-id="${p.id}" style="padding:4px 10px; font-size:0.8rem;">Save</button>
                  <button class="btn" style="background:#c62828; color:white; padding:4px 10px; font-size:0.8rem;" class="delete-product" data-id="${p.id}" onclick="deleteProduct('${p.id}')">Delete</button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;

      document.querySelectorAll(".save-stock").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.dataset.id;
          const stock = parseInt(document.querySelector(`.stock-input[data-id="${id}"]`).value, 10);
          await updateProduct(id, { stock });
        });
      });
    } catch (err) {
      wrapper.innerHTML = "<p>Failed to load products.</p>";
      console.error(err);
    }
  }

  async function updateProduct(id, updates) {
    const resp = await fetch(`/admin/products/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify(updates),
    });
    const msg = document.getElementById("inventory-message");
    if (resp.ok) {
      showMsg(msg, "Product updated.", "success");
    } else {
      const err = await resp.json();
      showMsg(msg, err.detail || "Update failed.", "error");
    }
  }

  window.deleteProduct = async (id) => {
    if (!confirm(`Delete product "${id}"?`)) return;
    const resp = await fetch(`/admin/products/${encodeURIComponent(id)}`, {
      method: "DELETE",
      credentials: "include",
    });
    const msg = document.getElementById("inventory-message");
    if (resp.ok) {
      document.getElementById(`row-${id}`)?.remove();
      showMsg(msg, "Product deleted.", "success");
    } else {
      showMsg(msg, "Delete failed.", "error");
    }
  };

  document.getElementById("add-product-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("new-name").value,
      description: document.getElementById("new-description").value,
      price: parseFloat(document.getElementById("new-price").value),
      category: document.getElementById("new-category").value,
      sku: document.getElementById("new-sku").value,
      stock: parseInt(document.getElementById("new-stock").value, 10),
    };
    const resp = await fetch("/admin/products", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify(payload),
    });
    const msg = document.getElementById("inventory-message");
    if (resp.ok) {
      showMsg(msg, "Product created.", "success");
      e.target.reset();
      loadProducts();
    } else {
      const err = await resp.json();
      showMsg(msg, err.detail || "Failed to create product.", "error");
    }
  });

  // ── SCIM Users ────────────────────────────────────────────────────────
  async function loadScimUsers() {
    const wrapper = document.getElementById("users-table-wrapper");
    try {
      const resp = await fetch("/scim/v2/Users", {
        headers: { Authorization: `Bearer ${SCIM_TOKEN}` },
      });
      if (!resp.ok) {
        wrapper.innerHTML = "<p>Failed to load SCIM users. Check SCIM token.</p>";
        return;
      }
      const data = await resp.json();
      const users = data.Resources || [];

      if (users.length === 0) {
        wrapper.innerHTML = "<p>No provisioned users yet.</p>";
        return;
      }

      wrapper.innerHTML = `
        <table class="admin-table">
          <thead>
            <tr><th>Username</th><th>Display Name</th><th>Role</th><th>Status</th><th>Actions</th></tr>
          </thead>
          <tbody>
            ${users.map((u) => {
              const role = u.roles?.[0]?.value || "standard";
              const active = u.active !== false;
              return `
                <tr id="scim-row-${u.id}">
                  <td>${u.userName}</td>
                  <td>${u.displayName || "—"}</td>
                  <td><span class="badge badge-${role}">${role}</span></td>
                  <td><span class="badge ${active ? "badge-active" : "badge-inactive"}">${active ? "Active" : "Inactive"}</span></td>
                  <td>
                    <button class="btn" style="background:#c62828; color:white; padding:4px 10px; font-size:0.8rem;"
                      onclick="deleteScimUser('${u.id}')">Remove</button>
                  </td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      `;
    } catch (err) {
      wrapper.innerHTML = "<p>Error loading SCIM users.</p>";
      console.error(err);
    }
  }

  window.deleteScimUser = async (id) => {
    if (!confirm("Remove this user?")) return;
    const resp = await fetch(`/scim/v2/Users/${id}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${SCIM_TOKEN}` },
    });
    const msg = document.getElementById("users-message");
    if (resp.ok || resp.status === 204) {
      document.getElementById(`scim-row-${id}`)?.remove();
      showMsg(msg, "User removed.", "success");
    } else {
      showMsg(msg, "Failed to remove user.", "error");
    }
  };

  document.getElementById("add-user-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      schemas: ["urn:ietf:params:scim:schemas:core:2.0:User"],
      userName: document.getElementById("new-username").value,
      displayName: document.getElementById("new-displayname").value,
      emails: [{ value: document.getElementById("new-username").value, primary: true }],
      roles: [{ value: document.getElementById("new-role").value, primary: true }],
      active: true,
    };
    const resp = await fetch("/scim/v2/Users", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${SCIM_TOKEN}`,
      },
      body: JSON.stringify(payload),
    });
    const msg = document.getElementById("users-message");
    if (resp.ok || resp.status === 201) {
      showMsg(msg, "User provisioned.", "success");
      e.target.reset();
      loadScimUsers();
    } else {
      const err = await resp.json();
      showMsg(msg, err.detail || "Failed to provision user.", "error");
    }
  });

  // ── Helpers ───────────────────────────────────────────────────────────
  function showMsg(el, text, type) {
    el.textContent = text;
    el.className = type;
    el.classList.remove("hidden");
    setTimeout(() => el.classList.add("hidden"), 4000);
  }

  // ── Init ──────────────────────────────────────────────────────────────
  loadAdminProfile();
});
