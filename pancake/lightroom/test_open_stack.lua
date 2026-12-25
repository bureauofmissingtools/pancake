-- Run with Lua 5.1 or LuaJIT from pancake/. Stub only the Lightroom SDK boundary.
local plugin = 'lightroom/Pancake.lrplugin/'
local info = assert(loadfile(plugin .. 'Info.lua'),
    'Pancake must register both Lightroom export commands')()
local commands = assert(info.LrExportMenuItems)
assert(#commands == 2, 'Expected originals and edited commands')
local service = assert(info.LrExportServiceProvider, 'Pancake must register context-menu export presets')

local photoPath = "/Photos/first's photo.dng"
local renderPath = "/tmp/Pancake-UUID/00001-first's photo.tif"
local app = "/Applications/Pancake's Copy.app"
local executable = "/Builds/Pancake's local build"
local connection = app
local secondPhotoPath = '/Photos/second.dng'
local secondRenderPath = '/tmp/Pancake-UUID/00002-second.tif'
local targetPhotos = {}
for _, path in ipairs { photoPath, secondPhotoPath } do
    targetPhotos[#targetPhotos + 1] = {
        getRawMetadata = function(_, key) assert(key == 'path'); return path end,
    }
end

local prefs = {}
local unique = os.tmpname()
os.remove(unique)
local request = unique .. ".paths"
local saved = '/Pictures/Pancake Stacker/Pancake-UUID'
local copyFailure, folderExists
local events, failure, cancel, appMissing, renderFailure, launchFailure, offline, partialRender
local failureTitle, failureSeverity
local function record(event) events[#events + 1] = event end
local sdk = {
    LrPrefs = { prefsForPlugin = function() return prefs end },
    LrView = { bind = function(key) return key end },
    LrApplication = {
        activeCatalog = function() return { getTargetPhotos = function() return targetPhotos end } end,
    },
    LrDialogs = {
        message = function(title, details, severity)
            failureTitle, failure, failureSeverity = title, details, severity
        end,
    },
    LrExportSession = function(params)
        assert(#params.photosToExport == 2)
        assert(params.exportSettings.LR_format == 'TIFF')
        assert(params.exportSettings.LR_export_bitDepth == 16)
        assert(params.exportSettings.LR_export_colorSpace == 'sRGB')
        assert(params.exportSettings.LR_tiff_compressionMethod == 'compressionMethod_ZIP')
        assert(not params.exportSettings.LR_size_doConstrain)
        local folder = prefs.keepRenders ~= false and saved or '/tmp/Pancake-UUID'
        assert(params.exportSettings.LR_export_destinationPathPrefix == folder)
        return {
            renditions = function()
                local renders = {}
                for _, path in ipairs { renderPath, secondRenderPath } do
                    renders[#renders + 1] = {
                        waitForRender = function()
                            record('render')
                            if renderFailure then return false, 'Render failure' end
                            return true, folder .. path:match("/[^/]+$")
                        end,
                    }
                end
                if partialRender then renders[2] = nil end
                return ipairs(renders)
            end,
        }
    end,
    LrFileUtils = {
        exists = function(path)
            if path == request then return false end
            if path == saved or path == '/tmp/Pancake-UUID' then return folderExists and 'directory' or false end
            if path == app then return 'directory' end
            if path == app .. '/Contents/MacOS/pancake-gui' or path == executable then
                return not appMissing and 'file'
            end
            if path == photoPath and offline then return false end
            return 'file'
        end,
        readFile = function(path) assert(path == '/Installed/Pancake.lrplugin/Connection.txt'); return connection end,
        createAllDirectories = function(path) assert(path == '/Pictures/Pancake Stacker'); return true end,
        createDirectory = function(path)
            assert(path == (prefs.keepRenders ~= false and saved or '/tmp/Pancake-UUID'))
            record('mkdir')
            return true
        end,
        copy = function(path, destination)
            assert(destination == saved .. path:match('/[^/]+$'))
            record('copy')
            if copyFailure and path == secondRenderPath then return false, 'Disk full' end
            return true
        end,
        delete = function(path)
            if path == request then return os.remove(path) end
            assert(path == saved or path == '/tmp/Pancake-UUID')
            record('delete')
            return true
        end,
    },
    LrPathUtils = {
        child = function(parent, leaf)
            if parent == '/tmp' and leaf == 'Pancake-UUID.paths' then return request end
            return parent .. '/' .. leaf
        end,
        getStandardFilePath = function(kind)
            if kind == 'pictures' then return '/Pictures' end
            assert(kind == 'temp')
            return '/tmp'
        end,
        leafName = function(path) return path:match('[^/]+$') end,
    },
    LrProgressScope = function()
        return { isCanceled = function() return cancel end, done = function() record('done') end }
    end,
    LrTasks = {
        pcall = pcall,
        startAsyncTask = function(task) task() end,
        execute = function(command)
            local file = assert(io.open(request, 'rb'))
            local payload = assert(file:read('*a'))
            assert(file:close())
            assert(command:find(" - < '" .. request .. "'", 1, true))
            assert(not command:find("photo", 1, true))
            local target = assert(command:match("('.*') %-%-lightroom"))
            local args = assert(io.popen("printf '%s\\n' " .. target)):read('*a')
            if command:find('--lightroom-open', 1, true) then
                assert(command:find('pancake-opened', 1, true))
                args = args .. '--lightroom-open\n'
            else
                assert(command:find('--lightroom-renders', 1, true) and not command:find('&', 1, true))
                args = args .. '--lightroom-renders\n'
            end
            record(args .. payload:gsub('%z', '\n'))
            return launchFailure and 1 or 0
        end,
    },
    LrUUID = { generateUUID = function() return 'UUID' end },
}

function import(name) return assert(sdk[name], name) end
MAC_ENV = true
_PLUGIN = { path = '/Installed/Pancake.lrplugin' }
package.path = plugin .. '?.lua;' .. package.path

local function runPreset(menu)
    events, failure = {}, nil
    local env = {}
    local filename = menu == 2 and 'Pancake (With Lightroom Edits).lrtemplate' or 'Pancake (Originals).lrtemplate'
    local preset = assert(loadfile(plugin .. service.builtInPresetsDir .. '/' .. filename))
    setfenv(preset, env)()
    assert(env.s.title == commands[menu].title)
    local settings = env.s.value
    assert(settings.exportServiceProvider == info.LrToolkitIdentifier)
    assert(settings.exportServiceProviderTitle == info.LrPluginName)
    local edited = menu == 2
    assert(settings[info.LrToolkitIdentifier .. '_withEdits'] == edited)
    local provider = dofile(plugin .. service.file)
    local properties = { withEdits = edited }
    provider.updateExportSettings(properties)
    assert(properties.LR_export_destinationType == 'tempFolder')
    assert(properties.LR_format == 'TIFF')
    assert(properties.LR_export_colorSpace == 'sRGB')
    assert(properties.LR_export_bitDepth == 16)
    assert(not properties.LR_size_doConstrain)
    local renditions = {}
    for i, path in ipairs { renderPath, secondRenderPath } do
        renditions[i] = {
            photo = targetPhotos[i],
            skipRender = function() record('skip') end,
            waitForRender = function()
                record('render')
                if renderFailure then return false, 'Render failure' end
                return true, path
            end,
        }
    end
    if partialRender then renditions[2] = nil end
    provider.processRenderedPhotos(nil, {
        propertyTable = properties,
        exportSession = {
            countRenditions = function() return #targetPhotos end,
            renditions = function() assert(not edited); return ipairs(renditions) end,
        },
        configureProgress = function() return sdk.LrProgressScope() end,
        renditions = function(_, args)
            assert(edited and args.stopIfCanceled)
            return ipairs(renditions)
        end,
    })
end

local function run(menu)
    events, failure = {}, nil
    dofile(plugin .. commands[menu].file)
end

local factory = {
    checkbox = function(_, value) return value end,
    static_text = function(_, value) return value end,
}
local provider = dofile(plugin .. assert(info.LrPluginInfoProvider, 'Expose TIFF storage in Plug-in Manager'))
local section = provider.sectionsForTopOfDialog(factory, {})[1]
assert(section.bind_to_object == prefs and section[1].value == 'keepRenders')
assert(prefs.keepRenders == true, 'Keep TIFFs by default even after a cold start')

local function confirmed(target, first, second)
    return table.concat({target, '--lightroom-open', first, second, ''}, '\n')
end
local bundleTarget = app .. '/Contents/MacOS/pancake-gui'
local function keptCommand(target)
    return confirmed(target, saved .. "/00001-first's photo.tif", saved .. '/00002-second.tif')
end

run(1)
assert(not failure, failure)
assert(#events == 1 and events[1] == confirmed(bundleTarget, photoPath, secondPhotoPath),
    'Originals must use the tab handoff, including for old bundle connections')

run(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'mkdir|render|render|done|' .. keptCommand(bundleTarget),
    'Keep complete TIFFs in Pictures and return immediately')

runPreset(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'render|render|done|mkdir|copy|copy|' .. keptCommand(bundleTarget),
    'Copy every preset rendition before Lightroom can reclaim it')

copyFailure = true
runPreset(2)
assert(failure:find('Disk full', 1, true))
assert(table.concat(events, '|') == 'render|render|done|mkdir|copy|copy|delete')
copyFailure = false

folderExists = true
run(2)
assert(failure and #events == 0, 'Never overwrite or clean up an existing stack')
folderExists = false

launchFailure = true
run(2)
assert(failure:find(saved, 1, true) and events[#events] ~= 'delete', 'Report where complete renders survived')
launchFailure = false

prefs.keepRenders = false
provider.sectionsForTopOfDialog(factory, {})
assert(not prefs.keepRenders, 'Reopening preferences must preserve opt-out')
local bundleArgs = table.concat({ app .. '/Contents/MacOS/pancake-gui', '--lightroom-renders',
    renderPath, secondRenderPath, '' }, '\n')
run(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'mkdir|render|render|done|' .. bundleArgs .. '|delete',
    'Temporary files require a blocking handoff')

renderFailure = true
run(2)
assert(failureTitle == 'Could not open photos in Pancake Stacker' and failureSeverity == 'critical')
assert(failure:find('Render failure', 1, true))
assert(table.concat(events, '|') == 'mkdir|render|done|delete')
renderFailure = false

cancel = true
run(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'mkdir|done|delete')
cancel = false

launchFailure = true
run(2)
assert(failure:find('Could not open Pancake Stacker', 1, true))
assert(events[#events] == 'delete')
launchFailure = false

appMissing = true
run(1)
assert(failure:find('Pancake Stacker Preferences', 1, true))
assert(#events == 0)
appMissing = false

partialRender = true
run(2)
assert(failure:find('full selection', 1, true))
assert(table.concat(events, '|') == 'mkdir|render|done|delete')
partialRender = false

offline = true
run(1)
assert(failure:find('offline', 1, true))
assert(#events == 0)
offline = false

targetPhotos = { targetPhotos[1], targetPhotos[1] }
run(1)
assert(failure:find('virtual copies', 1, true))
assert(#events == 0)

targetPhotos = { targetPhotos[1] }
run(1)
assert(failure:find('at least two', 1, true))
assert(#events == 0)

targetPhotos = {
    { getRawMetadata = function() return photoPath end },
    { getRawMetadata = function() return secondPhotoPath end },
}
runPreset(1)
assert(not failure, failure)
assert(table.concat(events, '|') == 'skip|skip|' .. confirmed(bundleTarget, photoPath, secondPhotoPath))

runPreset(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'render|render|done|' .. bundleArgs,
    'Temporary preset must wait until the receiving app exits')

renderFailure = true
runPreset(2)
assert(failureTitle == 'Could not open photos in Pancake Stacker' and failureSeverity == 'critical')
assert(failure:find('Render failure', 1, true))
assert(table.concat(events, '|') == 'render|done')
renderFailure = false

partialRender = true
runPreset(2)
assert(failure:find('full selection', 1, true))
assert(table.concat(events, '|') == 'render|done')
partialRender = false

cancel = true
runPreset(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'done')

cancel = false
connection = executable
local originalsCommand = confirmed(executable, photoPath, secondPhotoPath)

run(1)
assert(not failure, failure)
assert(#events == 1 and events[1] == originalsCommand, 'Standalone originals must request confirmation')

launchFailure = true
run(1)
assert(failure:find('Could not open Pancake Stacker', 1, true))
launchFailure = false

runPreset(1)
assert(not failure, failure)
assert(table.concat(events, '|') == 'skip|skip|' .. originalsCommand)

local editedArgs = table.concat({ executable, '--lightroom-renders', renderPath, secondRenderPath, '' }, '\n')
run(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'mkdir|render|render|done|' .. editedArgs .. '|delete')

runPreset(2)
assert(not failure, failure)
assert(table.concat(events, '|') == 'render|render|done|' .. editedArgs)

appMissing = true
run(1)
assert(failure:find('Pancake Stacker Preferences', 1, true))
assert(#events == 0)

appMissing = false
prefs.keepRenders = nil
runPreset(2)
assert(not failure, failure)
assert(events[#events] == keptCommand(executable), 'Keep TIFFs even before Plug-in Manager is opened')

-- An executable that starts and immediately fails must not look like a successful export.
connection = '/usr/bin/false'
sdk.LrTasks.execute = os.execute
runPreset(2)
assert(failure and failure:find(saved, 1, true), 'Lost export after a failed process launch')
assert(not io.open(request, 'rb'), 'Failed handoff left a path list behind')
connection = '/usr/bin/true'
runPreset(1)
assert(failure, 'Process exit alone must not count as delivery')

-- Drive the real shell with enough filenames to exceed typical argument limits.
connection = unique .. " Pancake's copy"
local fake = assert(io.open(connection, 'w'))
fake:write([[#!/bin/sh
[ "$1" = --lightroom-open ] && [ "$2" = - ] || exit 1
[ "$(tr -cd '\000' | wc -c)" -eq 4096 ] || exit 1
echo pancake-opened
]])
assert(fake:close())
assert(os.execute("chmod +x '" .. connection:gsub("'", "'\\''") .. "'") == 0)
targetPhotos = {}
for i = 1, 4096 do
    local path = "/Photos/Photographer's summer trip/2026/Day 1/\n" .. i .. "-é-" .. string.rep('a', 40) .. '.tif'
    targetPhotos[i] = { getRawMetadata = function() return path end }
end
run(1)
os.remove(connection)
assert(not failure, failure)
assert(not io.open(request, 'rb'), 'Confirmed handoff left a path list behind')
print('Lightroom export tests passed')
