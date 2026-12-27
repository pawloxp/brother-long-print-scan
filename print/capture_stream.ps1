# Write what the Brother driver would send for a test page to a .prn file (PrintToFile, nothing goes to the printer).
# The page has horizontal lines at known heights and the page number, for working out the units of the stream.
param(
    [string]$Out,
    [string]$Format = 'A3',          # start of a paper name in the driver's list, e.g. A3, A4
    [string]$Skip = 'Bez|Borderless',  # paper names to ignore; names are localized, checked with the Polish driver only
    [int]$Pages = 1,
    [string]$Source = '',            # part of a paper source name; empty = default
    [switch]$Color,
    [switch]$Blank,
    [switch]$ListSources,
    [string]$Printer = 'Brother MFC-J6520DW Printer'
)
Add-Type -AssemblyName System.Drawing.Common
$doc = New-Object System.Drawing.Printing.PrintDocument
$doc.PrinterSettings.PrinterName = $Printer
if (-not $doc.PrinterSettings.IsValid) { throw "no such printer: $Printer" }

if ($ListSources) {
    "paper sources:"; $doc.PrinterSettings.PaperSources | ForEach-Object { "  {0,-40} RawKind={1}" -f $_.SourceName, $_.RawKind }
    "resolutions:"; $doc.PrinterSettings.PrinterResolutions | ForEach-Object { "  {0} {1}x{2}" -f $_.Kind, $_.X, $_.Y }
    return
}

$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
$doc.PrinterSettings.PrintToFile = $true
$doc.PrinterSettings.PrintFileName = $Out
$doc.DocumentName = 'strip'
$doc.PrintController = New-Object System.Drawing.Printing.StandardPrintController
$doc.DefaultPageSettings.Color = [bool]$Color
$ps = $doc.PrinterSettings.PaperSizes | Where-Object { $_.PaperName -like "$Format (*" -and $_.PaperName -notmatch $Skip } | Select-Object -First 1
if (-not $ps) { throw "no paper size $Format" }
$doc.DefaultPageSettings.PaperSize = $ps
if ($Source) {
    $src = $doc.PrinterSettings.PaperSources | Where-Object { $_.SourceName -match $Source } | Select-Object -First 1
    if (-not $src) { throw "no paper source matching '$Source'" }
    $doc.DefaultPageSettings.PaperSource = $src
}
$doc.DefaultPageSettings.Margins = New-Object System.Drawing.Printing.Margins(0, 0, 0, 0)
$doc.OriginAtMargins = $false
$script:nr = 0
$script:info = ''
$doc.add_PrintPage({
    param($s, $e)
    $script:nr++
    $g = $e.Graphics
    $g.PageUnit = [System.Drawing.GraphicsUnit]::Millimeter
    $pa = $e.PageSettings.PrintableArea      # 1/100 inch
    $script:info = "page {0:N1} x {1:N1} mm; printable: x {2:N1}, y {3:N1}, {4:N1} x {5:N1} mm" -f ($e.PageBounds.Width * 0.254), ($e.PageBounds.Height * 0.254), ($pa.X * 0.254), ($pa.Y * 0.254), ($pa.Width * 0.254), ($pa.Height * 0.254)
    if (-not $Blank) {
        $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::Black, 0.3)
        $f = New-Object System.Drawing.Font('Arial', 12)
        $height = $e.PageBounds.Height * 0.254
        # positions counted from the paper edge
        $ox = $e.PageSettings.HardMarginX * 0.254; $oy = $e.PageSettings.HardMarginY * 0.254
        foreach ($y in 10, 50, 100, 200, 300, 400) {
            if ($y -lt $height - 5) {
                $g.DrawLine($pen, [single](20 - $ox), [single]($y - $oy), [single](200 - $ox), [single]($y - $oy))
                $g.DrawString("p$($script:nr) y=$y", $f, [System.Drawing.Brushes]::Black, [single](205 - $ox), [single]($y - 3 - $oy))
            }
        }
        if ($Color) {
            $g.FillRectangle([System.Drawing.Brushes]::Red, [single](30 - $ox), [single](20 - $oy), 20, 8)
            $g.FillRectangle([System.Drawing.Brushes]::Blue, [single](60 - $ox), [single](20 - $oy), 20, 8)
            $g.FillRectangle([System.Drawing.Brushes]::Yellow, [single](90 - $ox), [single](20 - $oy), 20, 8)
        }
    }
    $e.HasMorePages = ($script:nr -lt $Pages)
})
$doc.Print()
Start-Sleep -Seconds 3
"{0}: {1} B; {2}" -f (Split-Path $Out -Leaf), (Get-Item $Out).Length, $script:info
