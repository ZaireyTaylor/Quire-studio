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
        onTriggered: runner.connectSource("/bin/sh -c 'APP_DIR=\"$(cat \"$HOME/.config/quire_path\" 2>/dev/null || cat \"$HOME/.config/scriptorium_path\" 2>/dev/null || echo \"$HOME/Apps/Scriptorium\")\"; python3 \"$APP_DIR/tracker.py\" --main'")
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
                    onClicked: runner.connectSource("/bin/sh -c 'APP_DIR=\"$(cat \"$HOME/.config/quire_path\" 2>/dev/null || cat \"$HOME/.config/scriptorium_path\" 2>/dev/null || echo \"$HOME/Apps/Scriptorium\")\"; if [ -x \"$APP_DIR/launch.sh\" ]; then \"$APP_DIR/launch.sh\" & elif [ -x \"$APP_DIR/QuirePersonal\" ]; then \"$APP_DIR/QuirePersonal\" & else \"$APP_DIR/Quire\" & fi'")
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
                    var rel = (root.stats.breadcrumb_rel || "").replace(/'/g, "'\\''")
                    var fld = (root.stats.project_folder || "").replace(/'/g, "'\\''")
                    var ln = Number(root.stats.breadcrumb_line || 1)
                    var extra = rel ? (" '" + fld + "' --open '" + rel + "' --line " + ln) : ""
                    runner.connectSource("/bin/sh -c 'APP_DIR=\"$(cat \"$HOME/.config/quire_path\" 2>/dev/null || cat \"$HOME/.config/scriptorium_path\" 2>/dev/null || echo \"$HOME/Apps/Scriptorium\")\"; if [ -x \"$APP_DIR/QuirePersonal\" ]; then \"$APP_DIR/QuirePersonal\"" + extra + " & else python3 \"$APP_DIR/main.py\"" + extra + " & fi'")
                }
            }
        }
    }
}
