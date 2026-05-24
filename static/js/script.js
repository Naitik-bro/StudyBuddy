async function askAI() {

    let question = document.querySelector("textarea").value;

    document.getElementById("response").innerHTML =
    "Thinking...";

    let response = await fetch("/ask", {
        method: "POST",

        headers: {
            "Content-Type": "application/json"
        },

        body: JSON.stringify({
            question: question
        })
    });

    let data = await response.json();

    document.getElementById("response").innerHTML =
        data.answer;
}
async function uploadPDF() {

    let fileInput = document.getElementById("pdfFile");

    let file = fileInput.files[0];

    let formData = new FormData();

    formData.append("pdf", file);

    let response = await fetch("/upload", {

        method: "POST",

        body: formData

    });

    let data = await response.json();

    alert(data.message);
}