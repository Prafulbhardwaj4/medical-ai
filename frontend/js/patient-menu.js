// Records and Appointments show the same menu as the home page
document.addEventListener("DOMContentLoaded", async () => {
  const menu = document.getElementById("profile-menu");
  if (!menu) return;
  const home = new DOMParser().parseFromString(await (await fetch("my-health.html")).text(), "text/html");
  menu.querySelectorAll("button.profile-menu-item[onclick]").forEach(b => b.remove());
  home.querySelectorAll("#profile-menu button.profile-menu-item").forEach(source => {
    if (/Tutorial/.test(source.textContent) && !/appointments/.test(location.pathname)) return;
    const b = document.importNode(source, true);
    const action = (b.getAttribute("onclick") || "").match(/(\w+)\(\)\s*$/)?.[1];
    b.removeAttribute("onclick");
    b.onclick = () => {
      if (/Tutorial/.test(b.textContent) && typeof runAppointmentDemoTour === "function") runAppointmentDemoTour(true);
      else if (/Tutorial/.test(b.textContent) && /my-records/.test(location.pathname)) startTutorial("patient", "patient", "my-records", true);
      else if (action === "logout") logout();
      else if (action && typeof window[action] === "function") window[action]();
      else location.href = "my-health.html" + (action ? "?action=" + action : "");
    };
    menu.appendChild(b);
  });
});