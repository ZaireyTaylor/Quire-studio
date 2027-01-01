import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root
    preferredRepresentation: fullRepresentation
    property var stats: ({ "ok": false, "project": "No active project", "today_words": 0, "daily_goal": 500, "today_time_str": "0m", "daily_time_goal_mins": 45, "today_secs": 0, "book_total": 0, "book_goal": 100000, "book_pct": 0, "week_words": 0, "weekly_goal": 2500 })

    readonly property string findAppDir: 'APP_DIR="$(cat "$HOME/.config/quire_path" 2>/dev/null || cat "$HOME/.config/scriptorium_path" 2>/dev/null || echo "$HOME/Apps/Scriptorium")"; '

    function shellQuote(s) {
        return "'" + String(s).replace(/'/g, "'\\''") + "'"
    }
    function shellCommand(script) {
        return "/bin/sh -c " + shellQuote(root.findAppDir + script)
    }
    function statsCommand() {
        return shellCommand('python3 "$APP_DIR/tracker.py" --main')
    }
    function launchCommand(args) {
        var quoted = args.map(shellQuote).join(" ")
        return shellCommand('for app in launch.sh QuirePersonal Quire; do if [ -x "$APP_DIR/$app" ]; then "$APP_DIR/$app" ' + quoted + ' >/dev/null 2>&1 & break; fi; done')
    }

    P5Support.DataSource {
        id: runner
        engine: "executable"
        connectedSources: []
        onNewData: function(source, data) {
            if (data["stdout"]) {
                try { root.stats = JSON.parse(data["stdout"]) } catch (e) {}
            }
            disconnectSource(source)
        }
    }

    Timer {
        interval: 5000; running: true; repeat: true; triggeredOnStart: true
        onTriggered: runner.connectSource(root.statsCommand())
    }

    fullRepresentation: Item {
        Layout.minimumWidth: Kirigami.Units.gridUnit * 15
        Layout.minimumHeight: Kirigami.Units.gridUnit * 11
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.smallSpacing
            spacing: 6

            RowLayout {
                Layout.fillWidth: true
                Kirigami.Heading { level: 3; text: root.stats.project || "Quire Personal"; Layout.fillWidth: true; elide: Text.ElideRight }
                PlasmaComponents.Button {
                    text: "Open"
                    onClicked: runner.connectSource(root.launchCommand([]))
                }
            }

            PlasmaComponents.Label { text: "Today: " + (root.stats.today_words || 0) + " / " + (root.stats.daily_goal || 500) + " words" }
            PlasmaComponents.ProgressBar { Layout.fillWidth: true; from: 0; to: Math.max(1, root.stats.daily_goal || 500); value: root.stats.today_words || 0 }

            PlasmaComponents.Label { text: "Active Time: " + (root.stats.today_time_str || "0m") + " / " + (root.stats.daily_time_goal_mins || 45) + "m" }
            PlasmaComponents.ProgressBar { Layout.fillWidth: true; from: 0; to: Math.max(1, (root.stats.daily_time_goal_mins || 45) * 60); value: root.stats.today_secs || 0 }

            PlasmaComponents.Label { text: "Book: " + (root.stats.book_total || 0) + " / " + (root.stats.book_goal || 100000) + " (" + Number(root.stats.book_pct || 0).toFixed(1) + "%)" }
            PlasmaComponents.ProgressBar { Layout.fillWidth: true; from: 0; to: 100; value: root.stats.book_pct || 0 }

            PlasmaComponents.Label { opacity: 0.75; font.pointSize: 9; text: "Week: " + (root.stats.week_words || 0) + " / " + (root.stats.weekly_goal || 2500) + (root.stats.days_written_this_month ? "  •  " + root.stats.days_written_this_month + "d this mo" : "") + (root.stats.est_date_actual ? "  •  Est: " + root.stats.est_date_actual : "") }

            PlasmaComponents.Button {
                Layout.fillWidth: true
                visible: !!(root.stats.breadcrumb_next)
                text: "Next: " + (root.stats.breadcrumb_next || "")
                onClicked: {
                    var args = []
                    if (root.stats.breadcrumb_rel) {
                        args = [root.stats.project_folder || "", "--open", root.stats.breadcrumb_rel, "--line", Number(root.stats.breadcrumb_line || 1)]
                    }
                    runner.connectSource(root.launchCommand(args))
                }
            }
        }
    }
}
