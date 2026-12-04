
const dateElement = document.getElementById("current-date");
const timeElement = document.getElementById("current-time");

function updateClock() {
    const now = new Date();

    if (dateElement) {
        dateElement.textContent = now.toLocaleDateString("ru-RU", {
            day: "numeric",
            month: "long",
            year: "numeric"
        });
    }

    if (timeElement) {
        timeElement.textContent = now.toLocaleTimeString("ru-RU");
    }
}

updateClock();
setInterval(updateClock, 1000);


// Navigation

const navigationItems = document.querySelectorAll(".nav-item");

navigationItems.forEach(item => {
    item.addEventListener("click", event => {
        event.preventDefault();

        navigationItems.forEach(nav => {
            nav.classList.remove("active");
        });

        item.classList.add("active");
    });
});


// New investigation button

const newCaseButton = document.getElementById("new-case-button");

if (newCaseButton) {
    newCaseButton.addEventListener("click", () => {
        alert(
            "Модуль расследований будет подключён на следующем этапе разработки."
        );
    });
}


// Backend connection check

async function checkBackend() {
    try {
        const response = await fetch("/api/health");

        if (!response.ok) {
            throw new Error("Backend unavailable");
        }

        const data = await response.json();

        console.log("Backend connection:", data.status);

    } catch (error) {
        console.error("Backend connection failed:", error);
    }
}

checkBackend();
