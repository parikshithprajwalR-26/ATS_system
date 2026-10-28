# Start Docker containers in the background
docker compose up -d

Write-Host ""
Write-Host "  =================================================" -ForegroundColor DarkGray
Write-Host "    ATS RESUME SCREENING SYSTEM  -  Ready in Docker" -ForegroundColor Green
Write-Host "  =================================================" -ForegroundColor DarkGray
Write-Host ""
Write-Host "  >  Recruiter Dashboard : " -NoNewline -ForegroundColor White
Write-Host "http://localhost/" -ForegroundColor Cyan
Write-Host "  >  Candidate AI Portal : " -NoNewline -ForegroundColor White
Write-Host "http://localhost/candidate.html" -ForegroundColor Cyan
Write-Host "  >  Backend API         : " -NoNewline -ForegroundColor White
Write-Host "http://localhost:8000/" -ForegroundColor Blue
Write-Host "  >  API Swagger Docs    : " -NoNewline -ForegroundColor White
Write-Host "http://localhost:8000/docs" -ForegroundColor Yellow
Write-Host "  >  Qdrant Vector DB    : " -NoNewline -ForegroundColor White
Write-Host "http://localhost:6335/dashboard" -ForegroundColor Magenta
Write-Host ""
Write-Host "  =================================================" -ForegroundColor DarkGray
Write-Host "  Opening http://localhost in your browser..." -ForegroundColor DarkGray
Write-Host ""

Start-Process "http://localhost"
