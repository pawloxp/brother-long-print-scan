#Requires -Version 7
# Strip -> pages of the Brother driver, written to a .prn file (PrintToFile, nothing goes to the printer).
# Every page is a slice whose height is a multiple of one head pass (838 rows at 600 dpi). A black 2x2 px dot at the left
# edge at the start of each pass makes the driver start its passes exactly every 838 rows, so join_pages.py can join them.
#
#   from a PDF:    .\slices_to_prn.ps1 -Out x.prn -Slices dir\slices.json -Color      (slices.json from pdf_to_slices.py)
#   test pattern:  .\slices_to_prn.ps1 -Out x.prn -LengthMm 900 [-Color]
param(
    [Parameter(Mandatory)] [string]$Out,           # .prn to write; a .json with the dimensions is written next to it
    [double]$LengthMm = 900,                       # strip length for the test pattern
    [string]$Slices = '',
    [switch]$Color,
    [int]$PassRows = 838,
    [int]$PassesPerPage = 0,                       # 0 = as many as fit (12)
    [string]$Printer = 'Brother MFC-J6520DW Printer'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing.Common
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
$json = [System.IO.Path]::ChangeExtension($Out, '.json')
Remove-Item -LiteralPath $Out, $json -ErrorAction Ignore
$doc = New-Object System.Drawing.Printing.PrintDocument
$doc.PrinterSettings.PrinterName = $Printer
if (-not $doc.PrinterSettings.IsValid) { throw "no such printer: $Printer" }
$doc.PrinterSettings.PrintToFile = $true
$doc.PrinterSettings.PrintFileName = $Out
$doc.DocumentName = 'strip'
$doc.PrintController = New-Object System.Drawing.Printing.StandardPrintController
$doc.DefaultPageSettings.Color = [bool]$Color
$doc.DefaultPageSettings.PaperSize = New-Object System.Drawing.Printing.PaperSize('Custom', 1169, 1700)   # 296.9 x 431.8 mm
$doc.OriginAtMargins = $false

$images = @()
$imageRows = 0
if ($Slices) {
    $w = Get-Content -Raw -Encoding utf8 $Slices | ConvertFrom-Json
    $images = @($w.slices)
    $imageRows = [int]$w.rows
}
$st = @{ error = ''; nr = 0; dpi = 0; Wp = 0; Hp = 0; Hc = 0; pages = 0; rows = 0 }

$doc.add_PrintPage({
    param($s, $e)
    $g = $e.Graphics
    if ($st.nr -eq 0) {
        $st.dpi = [int]$g.DpiY
        $pa = $e.PageSettings.PrintableArea
        $st.Wp = [int][math]::Floor($pa.Width / 100 * $g.DpiX)
        $st.Hp = [int][math]::Floor($pa.Height / 100 * $g.DpiY)
        $st.Hc = [int]([math]::Floor($st.Hp / $PassRows) * $PassRows)
        if ($PassesPerPage -gt 0) { $st.Hc = [int]([math]::Min($st.Hc, $PassesPerPage * $PassRows)) }
        if ($images.Count) {
            $st.rows = $imageRows
            $st.pages = $images.Count
        } else {
            $st.rows = [int][math]::Ceiling($LengthMm / 25.4 * $st.dpi)
            $st.pages = [int][math]::Ceiling($st.rows / $st.Hc)
        }
    }
    $k = $st.nr
    $mm = $st.dpi / 25.4
    $g.PageUnit = [System.Drawing.GraphicsUnit]::Pixel
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::None
    $g.SetClip((New-Object System.Drawing.Rectangle(0, 0, $st.Wp, $st.Hc)))

    if ($images.Count) {
        # pixel for pixel, no scaling
        # an exception thrown here would not stop the script, so it is kept and raised after Print()
        try {
            $img = [System.Drawing.Image]::FromFile($images[$k])
            if ($img.Width -ne $st.Wp -or $img.Height -gt $st.Hc) { throw "slice $($images[$k]) is $($img.Width) x $($img.Height) px, the page takes $($st.Wp) x $($st.Hc)" }
        } catch {
            $st.error = "$_"
            $e.Cancel = $true
            return
        }
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::Half
        $g.DrawImage($img, (New-Object System.Drawing.Rectangle(0, 0, $img.Width, $img.Height)), 0, 0, $img.Width, $img.Height, [System.Drawing.GraphicsUnit]::Pixel)
        $img.Dispose()
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::Default
    }

    # pass dots, only where there is still strip left
    for ($j = 0; $j * $PassRows -lt $st.Hc -and ($k * $st.Hc + $j * $PassRows) -lt $st.rows; $j++) {
        $g.FillRectangle([System.Drawing.Brushes]::Black, 2, $j * $PassRows, 2, 2)
    }

    if (-not $images.Count) {
        # test pattern in strip coordinates
        $g.TranslateTransform(0, -$k * $st.Hc)
        $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::Black, [single](0.25 * $mm))
        $f = New-Object System.Drawing.Font('Arial', [single](3.5 * $mm), [System.Drawing.GraphicsUnit]::Pixel)
        $y0 = $k * $st.Hc; $y1 = $y0 + $st.Hc
        $end = $st.rows
        foreach ($x in 15, 270) {
            $g.DrawLine($pen, [single]($x * $mm), [single]$y0, [single]($x * $mm), [single][math]::Min($y1, $end))
        }
        for ($y = 0; $y -le $LengthMm; $y += 10) {
            $py = $y * $mm
            # a diagonal that starts at y reaches 100 mm further, possibly onto the next page
            if ($py -lt $y0 - 110 * $mm -or $py -gt $y1 + 20 * $mm) { continue }
            $to = if ($y % 50 -eq 0) { 60 } else { 28 }
            $g.DrawLine($pen, [single](20 * $mm), [single]$py, [single]($to * $mm), [single]$py)
            if ($y % 50 -eq 0) {
                $g.DrawString("$y mm", $f, [System.Drawing.Brushes]::Black, [single](64 * $mm), [single]($py - 2.2 * $mm))
            }
            if ($y % 100 -eq 0 -and $y + 100 -le $LengthMm) {
                $g.DrawLine($pen, [single](120 * $mm), [single]$py, [single](220 * $mm), [single]($py + 100 * $mm))
                if ($Color) {
                    $g.FillRectangle([System.Drawing.Brushes]::Red, [single](230 * $mm), [single]($py + 5 * $mm), [single](10 * $mm), [single](6 * $mm))
                    $g.FillRectangle([System.Drawing.Brushes]::Blue, [single](242 * $mm), [single]($py + 5 * $mm), [single](10 * $mm), [single](6 * $mm))
                    $g.FillRectangle([System.Drawing.Brushes]::Yellow, [single](254 * $mm), [single]($py + 5 * $mm), [single](10 * $mm), [single](6 * $mm))
                }
            }
        }
    }
    $st.nr++
    $e.HasMorePages = ($st.nr -lt $st.pages)
})
$doc.Print()
Start-Sleep -Seconds 3
if ($st.error) {
    Remove-Item -LiteralPath $Out -ErrorAction Ignore
    throw $st.error
}
$info = [ordered]@{ dpi = $st.dpi; width_px = $st.Wp; page_px = $st.Hp; slice_px = $st.Hc; pass_rows = $PassRows; pages = $st.pages
                    rows = $st.rows; length_mm = [math]::Round($st.rows / $st.dpi * 25.4, 1); color = [bool]$Color }
$info | ConvertTo-Json | Set-Content -Encoding utf8 $json
"{0}: {1} B; {2} dpi, printable {3} x {4} px, slice {5} px ({6:N1} mm), pages {7}" -f (Split-Path $Out -Leaf), (Get-Item $Out).Length, $st.dpi, $st.Wp, $st.Hp, $st.Hc, ($st.Hc / $st.dpi * 25.4), $st.pages
