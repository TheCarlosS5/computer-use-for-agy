# Lista los elementos de interfaz de una ventana con UI Automation (lo usa server.py).
# Salida JSON: {"root":[x,y,w,h], "items":[[nombre, tipo, x, y, w, h, habilitado], ...]}
# Las coordenadas pueden estar virtualizadas por DPI; server.py las reescala con el rectangulo raiz.
#   uia.ps1 -Hwnd 1234      una consulta y sale
#   uia.ps1 -Loop           worker persistente: lee un hwnd por linea de stdin, responde una linea JSON
param([long]$Hwnd = 0, [int]$Max = 250, [switch]$Loop)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$CT = [System.Windows.Automation.ControlType]
$kinds = @($CT::Button, $CT::Edit, $CT::MenuItem, $CT::ListItem, $CT::TabItem, $CT::Hyperlink, $CT::CheckBox,
           $CT::RadioButton, $CT::ComboBox, $CT::TreeItem, $CT::SplitButton, $CT::Slider, $CT::Spinner,
           $CT::DataItem, $CT::Text, $CT::Document, $CT::MenuBar, $CT::Image)
$kinds += $CT::Pane  # controles Win32 clasicos (Button/Edit/Static) aparecen como Pane
$conds = [System.Windows.Automation.Condition[]]@($kinds | ForEach-Object {
    New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, $_) })
$cond = New-Object System.Windows.Automation.OrCondition($conds)
$win32 = @{ 'Button' = 'Button'; 'Edit' = 'Edit'; 'Static' = 'Text'; 'ComboBox' = 'ComboBox'; 'RichEdit20W' = 'Edit' }

function Get-Elements([long]$h) {
    $root = $A::FromHandle([IntPtr]$h)
    $found = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
    $r = $root.Current.BoundingRectangle
    $items = New-Object System.Collections.ArrayList
    foreach ($e in $found) {
        if ($items.Count -ge $Max) { break }
        try {
            $c = $e.Current
            if ($c.IsOffscreen) { continue }
            $b = $c.BoundingRectangle
            if ($b.IsEmpty -or $b.Width -lt 2 -or $b.Height -lt 2) { continue }
            $type = $c.ControlType.ProgrammaticName -replace '^ControlType\.', ''
            if ($type -eq 'Pane') {
                if (-not $win32.ContainsKey($c.ClassName)) { continue }
                $type = $win32[$c.ClassName]
            }
            $name = $c.Name
            if (-not $name -and ($type -eq 'Text' -or $type -eq 'Image')) { continue }
            [void]$items.Add(@($name, $type, [int]$b.X, [int]$b.Y, [int]$b.Width, [int]$b.Height, $c.IsEnabled))
        } catch { }
    }
    # con un solo elemento PowerShell aplana la lista: server.py lo corrige
    return (@{ root = @([int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height); items = $items } |
            ConvertTo-Json -Compress -Depth 4)
}

if ($Loop) {
    [Console]::Out.WriteLine('{"ready":true}')
    while ($null -ne ($line = [Console]::In.ReadLine())) {
        try { $out = Get-Elements ([long]$line.Trim()) }
        catch { $out = (@{ error = "$_" } | ConvertTo-Json -Compress) }
        [Console]::Out.WriteLine($out)
        [Console]::Out.Flush()
    }
} else {
    Get-Elements $Hwnd
}
