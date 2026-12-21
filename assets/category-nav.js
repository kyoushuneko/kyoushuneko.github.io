(function () {
  function openCategory() {
    const key = new URLSearchParams(location.hash.slice(1)).get("cat");
    if (!key) return;
    const button = Array.from(document.querySelectorAll(".sidebar-cat[data-cat]")).find(
      el => el.dataset.cat.toLowerCase().replaceAll(" ", "-") === key
    );
    if (!button) return;
    button.classList.remove("open");
    button.click();
    document.querySelectorAll(".tab").forEach(tab => {
      tab.classList.toggle("active", tab.textContent.trim() === button.dataset.cat);
    });
  }
  openCategory();
  window.addEventListener("hashchange", openCategory);
})();
