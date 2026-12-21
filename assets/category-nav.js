(function () {
  function slugify(value) {
    return String(value || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
  }

  function cleanSlug(value) {
    return slugify(String(value || "").replace(/\s*\([^)]*\)\s*/g, " "));
  }

  function compact(value) {
    return String(value || "")
      .replace(/\s*\([^)]*\)\s*/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "");
  }

  function applyHash() {
    var raw = location.hash.slice(1);
    if (!raw) return;
    var params = new URLSearchParams(raw);
    var colKey = params.get("col");
    var catKey = params.get("cat");

    if (colKey && typeof window.setCollection === "function") {
      var colSlug = slugify(colKey);
      var colCompact = compact(colKey);
      var colBtn = Array.from(document.querySelectorAll(".sidebar-col[data-col]")).find(function (el) {
        var name = el.dataset.col || "";
        return (
          name.toLowerCase() === colKey.toLowerCase() ||
          slugify(name) === colSlug ||
          cleanSlug(name) === colSlug ||
          compact(name) === colCompact
        );
      });
      if (colBtn) {
        window.setCollection(colBtn.dataset.col, colBtn);
        return;
      }
      // Single-collection categories (e.g. Free STL, Historical, Modern Warfare, Anime Fan Art) live as direct category buttons.
      var directCat = Array.from(document.querySelectorAll(".sidebar-cat-direct[data-cat]")).find(function (el) {
        var catName = el.dataset.cat || "";
        var colName = el.dataset.col || "";
        return (
          slugify(colName) === colSlug ||
          cleanSlug(colName) === colSlug ||
          compact(colName) === colCompact ||
          slugify(catName) === colSlug ||
          cleanSlug(catName) === colSlug ||
          compact(catName) === colCompact
        );
      });
      if (directCat && typeof window.setCategory === "function") {
        window.setCategory(directCat.dataset.cat, directCat);
        return;
      }
    }

    if (catKey && typeof window.setCategory === "function") {
      var catSlug = slugify(catKey);
      var catBtn = Array.from(document.querySelectorAll(".sidebar-cat[data-cat]")).find(function (el) {
        var name = el.dataset.cat || "";
        return (
          name.toLowerCase().replaceAll(" ", "-") === catKey.toLowerCase() ||
          slugify(name) === catSlug
        );
      });
      if (!catBtn) return;
      var allBtn = Array.from(document.querySelectorAll(".sidebar-col[data-cat-all]")).find(function (el) {
        return el.dataset.catAll === catBtn.dataset.cat;
      });
      window.setCategory(catBtn.dataset.cat, allBtn || catBtn);
    }
  }

  applyHash();
  window.addEventListener("hashchange", applyHash);
})();
