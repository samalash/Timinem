const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('loop')
		.setDescription('Sets loop mode (song | queue | off).')
        .addStringOption(option =>
            option.setName('mode')
                .setDescription('Choose loop mode.')
                .setRequired(true)
                .addChoice('Song', 'song')
                .addChoice('Queue', 'queue')
                .addChoice('Off', 'off')),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;
        const arg1 = interaction.options.getString("mode");

        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        } else{
            console.log("Old: " + serverQueue().loop);
            serverQueue().loop = arg1;
            console.log("New: " + serverQueue().loop);
        
        }
		
	},
};