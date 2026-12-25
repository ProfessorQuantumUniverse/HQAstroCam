// Adds a copy button to every code block.
for (const box of document.querySelectorAll('.code')) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = 'Copy';
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(box.querySelector('pre').textContent.trim());
      button.textContent = 'Copied';
    } catch {
      button.textContent = 'Not possible';
    }
    setTimeout(() => { button.textContent = 'Copy'; }, 1800);
  });
  box.append(button);
}
